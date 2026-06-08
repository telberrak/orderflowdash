from __future__ import annotations

import dataclasses
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from zoneinfo import ZoneInfo

from orderflowdash.data.bar_builder import bar_bucket_start, merge_live_candle, resample_bars, resolve_htf_timezone
from orderflowdash.data.market_state import Bar, MarketSnapshot, Tick
from orderflowdash.data.session_store import SessionStore
from orderflowdash.data.tick_aggregator import SessionTickAggregator
from orderflowdash.data.tick_processor import (
    TickProcessor,
    classify_ticks_tick_rule,
    metrics_from_ticks,
)
from orderflowdash.data.vwap_calculator import compute_vwap, compute_vwap_from_ticks
from orderflowdash.engines.volume_profile_engine import VolumeProfileEngine, VolumeProfileResult
from orderflowdash.models.instrument_metadata import InstrumentMetadata, InstrumentRegistry
from orderflowdash.settings import AppSettings, load_settings

logger = logging.getLogger(__name__)

TIMEFRAME_MAP: dict[str, tuple[str, str]] = {
    "1m": ("1 min", "1 D"),
    "2m": ("2 mins", "1 D"),
    "5m": ("5 mins", "1 W"),
    "15m": ("15 mins", "2 W"),
    "1H": ("1 hour", "3 M"),
    "4H": ("4 hours", "6 M"),
    "Daily": ("1 day", "2 Y"),
    "Weekly": ("1 week", "2 Y"),
    "Monthly": ("1 month", "5 Y"),
}

HTF_TIMEFRAMES = ("Daily", "4H", "1H", "15m", "5m")
HTF_MIN_BARS = 5
# Do not rewrite these on sub-second fast polls (distorts HTF bias).
# Only Daily is frozen on fast polls; 4H/1H must track the live candle.
HTF_SKIP_FAST_TICK_UPDATE = frozenset({"Daily"})
HTF_LIVE_UPDATE_TFS = frozenset({"4H", "1H", "5m", "15m", "1m", "2m"})
_NY = ZoneInfo("America/New_York")

_loop_threads: set[int] = set()
_loop_lock = threading.Lock()
_client_instance = 0
_client_instance_lock = threading.Lock()


def _ensure_event_loop() -> None:
    import asyncio

    thread_id = threading.get_ident()
    with _loop_lock:
        if thread_id in _loop_threads:
            return
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            try:
                loop = asyncio.get_event_loop()
                if loop.is_closed():
                    raise RuntimeError("closed loop")
            except RuntimeError:
                asyncio.set_event_loop(asyncio.new_event_loop())
        try:
            from ib_insync import util

            util.startLoop()
        except Exception as exc:
            logger.warning("Could not start ib_insync event loop: %s", exc)
        _loop_threads.add(thread_id)


class IBKRClient:
    """Full IBKR integration: contracts, historical bars, live quotes, tick-by-tick."""

    def __init__(
        self,
        registry: InstrumentRegistry | None = None,
        settings: AppSettings | None = None,
    ) -> None:
        _ensure_event_loop()
        self.registry = registry or InstrumentRegistry.from_yaml()
        self.settings = settings or load_settings()
        self.session_store = SessionStore()
        self.volume_engine = VolumeProfileEngine(
            value_area_pct=self.settings.volume_profile.value_area_pct
        )

        self._ib: Any = None
        self._connected = False
        self._last_connect_attempt = 0.0
        self._contracts: dict[str, Any] = {}
        self._tickers: dict[str, Any] = {}
        self._processors: dict[str, TickProcessor] = {}
        self._aggregators: dict[str, SessionTickAggregator] = {}
        self._bar_cache: dict[str, tuple[float, list[Bar]]] = {}
        self._daily_cache: dict[str, tuple[float, list[Bar]]] = {}
        self._intraday_cache: dict[str, tuple[float, list[Bar]]] = {}
        self._htf_cache: dict[str, tuple[float, dict[str, list[Bar]]]] = {}
        self._historical_ticks_loaded: set[str] = set()
        self._live_snapshot_cache: dict[str, MarketSnapshot] = {}
        self._assigned_client_id: int | None = None
        self._ib_lock = threading.RLock()
        self._last_trade_fp: dict[str, tuple] = {}
        self._tbt_seen: dict[str, set[tuple]] = {}
        self._tbt_seen_max = 20_000

    def _log_data(self) -> bool:
        return self.settings.ibkr.log_data

    def _log_bars(self, kind: str, symbol: str, timeframe: str, bars: list[Bar]) -> None:
        if not self._log_data():
            return
        if not bars:
            logger.info("IBKR %s bars %s %s: 0 bars received", kind, symbol, timeframe)
            return
        first, last = bars[0], bars[-1]
        logger.info(
            "IBKR %s bars %s %s: count=%d range=%s..%s O=%.2f C=%.2f V=%.0f",
            kind,
            symbol,
            timeframe,
            len(bars),
            first.timestamp.isoformat(),
            last.timestamp.isoformat(),
            first.open,
            last.close,
            last.volume,
        )

    def _log_quote(self, symbol: str, ticker) -> None:
        if not self._log_data():
            return
        bid = getattr(ticker, "bid", None)
        ask = getattr(ticker, "ask", None)
        last = getattr(ticker, "last", None)
        last_size = getattr(ticker, "lastSize", None)
        logger.info(
            "IBKR quote %s: bid=%s ask=%s last=%s size=%s",
            symbol,
            bid,
            ask,
            last,
            last_size,
        )

    @property
    def connected(self) -> bool:
        if self._ib is None:
            return False
        try:
            return self._ib.isConnected()
        except Exception:
            return False

    def market_data_active(self, symbol: str) -> bool:
        if not self.connected:
            return False
        ticker = self._tickers.get(symbol.upper())
        if ticker is not None:
            last = getattr(ticker, "last", None)
            bid = getattr(ticker, "bid", None)
            ask = getattr(ticker, "ask", None)
            if last and last > 0:
                return True
            if bid and bid > 0 and ask and ask > 0:
                return True
        cache_key = f"{symbol}:5m"
        cached = self._bar_cache.get(cache_key)
        if cached and cached[1]:
            return True
        return False

    def _client_id(self) -> int:
        """Unique client id per IBKRClient instance (avoids TWS 'already in use')."""
        global _client_instance
        with _client_instance_lock:
            _client_instance += 1
            instance = _client_instance
        return self.settings.ibkr.client_id + (os.getpid() % 50) * 100 + instance

    def connect(self) -> bool:
        _ensure_event_loop()
        with self._ib_lock:
            return self._connect_unlocked()

    def _connect_unlocked(self) -> bool:
        now = time.time()
        if now - self._last_connect_attempt < self.settings.ibkr.reconnect_interval_sec:
            if self.connected:
                return True
        self._last_connect_attempt = now

        try:
            from ib_insync import IB

            if self._ib is None:
                self._ib = IB()

            if not self.connected:
                client_id = self._client_id()
                self._assigned_client_id = client_id
                self._ib.connect(
                    self.settings.ibkr.host,
                    self.settings.ibkr.port,
                    clientId=client_id,
                    readonly=True,
                )
                self._ib.reqMarketDataType(1)
            self._connected = self.connected
            if self._connected and self._log_data():
                logger.info(
                    "IBKR connected host=%s port=%s clientId=%s",
                    self.settings.ibkr.host,
                    self.settings.ibkr.port,
                    self._assigned_client_id,
                )
            return self._connected
        except Exception as exc:
            logger.warning("IBKR connect failed: %s", exc)
            self._connected = False
            return False

    def disconnect(self) -> None:
        with self._ib_lock:
            if self._ib and self.connected:
                try:
                    self._ib.disconnect()
                except Exception:
                    pass
            self._connected = False
            self._contracts.clear()
            self._tickers.clear()
            self._live_snapshot_cache.clear()

    def reconnect_if_needed(self) -> bool:
        if self.connected:
            return True
        return self.connect()

    def _get_aggregator(self, symbol: str) -> SessionTickAggregator:
        if symbol not in self._aggregators:
            self._aggregators[symbol] = SessionTickAggregator(
                symbol,
                max_ticks=self.settings.volume_profile.max_session_ticks,
            )
        return self._aggregators[symbol]

    def _get_contract(self, symbol: str):
        if symbol in self._contracts:
            return self._contracts[symbol]

        from ib_insync import Future

        meta = self.registry.get(symbol)
        exchange = getattr(meta, "ib_exchange", None) or meta.exchange
        currency = getattr(meta, "ib_currency", None) or meta.currency
        ib_symbol = getattr(meta, "ib_symbol", None) or meta.symbol

        template = Future(symbol=ib_symbol, exchange=exchange, currency=currency)
        details = self._ib.reqContractDetails(template)
        if details:
            candidates = [d.contract for d in details]
        else:
            qualified = self._ib.qualifyContracts(template)
            if not qualified:
                raise ValueError(f"Could not qualify IBKR contract for {symbol}")
            candidates = list(qualified)

        today = datetime.now(timezone.utc).strftime("%Y%m%d")
        active = [
            c
            for c in candidates
            if getattr(c, "lastTradeDateOrContractMonth", "") >= today
        ]
        contract = sorted(active or candidates, key=lambda c: c.lastTradeDateOrContractMonth)[0]
        self._contracts[symbol] = contract
        if self._log_data():
            logger.info(
                "IBKR contract %s: %s local=%s exp=%s exchange=%s",
                symbol,
                contract.symbol,
                getattr(contract, "localSymbol", ""),
                getattr(contract, "lastTradeDateOrContractMonth", ""),
                getattr(contract, "exchange", ""),
            )
        return contract

    def _subscribe_market_data(self, symbol: str) -> Any:
        if symbol in self._tickers:
            return self._tickers[symbol]

        contract = self._get_contract(symbol)
        ticker = self._ib.reqMktData(contract, "", False, False)
        self._ib.sleep(0.5)

        try:
            self._ib.reqTickByTickData(contract, "AllLast", 0, False)
        except Exception:
            pass

        self._tickers[symbol] = ticker
        if symbol not in self._processors:
            self._processors[symbol] = TickProcessor()
        if self._log_data():
            logger.info("IBKR subscribed market data: %s", symbol)
            self._log_quote(symbol, ticker)
        return ticker

    def _bar_timestamp(self, value) -> datetime:
        if isinstance(value, datetime):
            return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        from datetime import date

        if isinstance(value, date):
            return datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
        raise TypeError(f"Unsupported bar timestamp type: {type(value)!r}")

    def _raw_to_bars(self, raw) -> list[Bar]:
        return [
            Bar(
                timestamp=self._bar_timestamp(rb.date),
                open=rb.open,
                high=rb.high,
                low=rb.low,
                close=rb.close,
                volume=float(rb.volume),
            )
            for rb in raw
        ]

    def _fetch_bars(self, symbol: str, timeframe: str) -> list[Bar]:
        cache_key = f"{symbol}:{timeframe}"
        ttl = self.settings.ibkr.historical_cache_sec
        cached = self._bar_cache.get(cache_key)
        if cached and time.time() - cached[0] < ttl:
            if self._log_data():
                logger.debug("IBKR bars cache hit %s %s (%d bars)", symbol, timeframe, len(cached[1]))
            return cached[1]

        bar_size, duration = TIMEFRAME_MAP.get(timeframe, ("5 mins", "1 W"))
        contract = self._get_contract(symbol)
        raw = self._ib.reqHistoricalData(
            contract,
            endDateTime="",
            durationStr=duration,
            barSizeSetting=bar_size,
            whatToShow="TRADES",
            useRTH=False,
            formatDate=1,
        )
        bars = self._raw_to_bars(raw)
        self._bar_cache[cache_key] = (time.time(), bars)
        self._log_bars("historical", symbol, timeframe, bars)
        return bars

    def _fetch_htf_bars(self, symbol: str) -> dict[str, list[Bar]]:
        cached = self._htf_cache.get(symbol)
        ttl = max(
            5.0,
            float(getattr(self.settings.worker, "analysis_interval_sec", 5.0)),
        )
        if cached and time.time() - cached[0] < ttl:
            return cached[1]

        one_hour = self._fetch_bars(symbol, "1H")
        htf_tz = resolve_htf_timezone()
        if len(one_hour) >= HTF_MIN_BARS:
            four_hour = resample_bars(one_hour, "4H", timezone_name=htf_tz)
            if self._log_data():
                logger.info(
                    "IBKR 4H (%s-resampled from 1H) %s: %d bars from %d 1H bars",
                    htf_tz,
                    symbol,
                    len(four_hour),
                    len(one_hour),
                )
        else:
            four_hour = self._fetch_bars(symbol, "4H")
            if self._log_data():
                logger.warning(
                    "IBKR 4H fallback native %s: %d bars (1H had %d)",
                    symbol,
                    len(four_hour),
                    len(one_hour),
                )

        htf: dict[str, list[Bar]] = {
            "4H": four_hour,
            "1H": one_hour,
            "Daily": self._fetch_bars(symbol, "Daily"),
        }
        for tf in ("15m", "5m"):
            htf[tf] = self._fetch_bars(symbol, tf)

        self._htf_cache[symbol] = (time.time(), htf)
        return htf

    def _merge_session_into_daily(
        self,
        daily_bars: list[Bar],
        *,
        session_high: float | None,
        session_low: float | None,
        current_price: float,
        intraday: list[Bar],
        meta: InstrumentMetadata,
    ) -> list[Bar]:
        """Replace/add today's daily bar from live session so Daily bias matches the current day."""
        if (
            session_high is None
            or session_low is None
            or current_price <= 0
            or session_high < session_low
        ):
            return daily_bars

        day_open = intraday[0].open if intraday else (daily_bars[-1].close if daily_bars else current_price)
        htf_tz = resolve_htf_timezone()
        today = bar_bucket_start(datetime.now(timezone.utc), 1440, timezone_name=htf_tz)
        if htf_tz.upper() in ("UTC", "ETC/UTC", "GMT"):
            today_date = today.date()
        else:
            today_date = today.astimezone(_NY).date()
        session_bar = Bar(
            timestamp=today,
            open=meta.round_to_tick(day_open),
            high=meta.round_to_tick(session_high),
            low=meta.round_to_tick(session_low),
            close=meta.round_to_tick(current_price),
            volume=sum(b.volume for b in intraday) if intraday else 0.0,
        )

        if not daily_bars:
            return [session_bar]

        last = daily_bars[-1]
        if htf_tz.upper() in ("UTC", "ETC/UTC", "GMT"):
            last_day = last.timestamp.date()
        else:
            last_day = last.timestamp.astimezone(_NY).date()
        if last_day == today_date:
            return [*daily_bars[:-1], session_bar]
        if last_day < today_date:
            return [*daily_bars, session_bar]
        return daily_bars

    def _refresh_live_htf_candles(
        self,
        htf_bars: dict[str, list[Bar]],
        price: float,
        meta: InstrumentMetadata,
        *,
        symbol: str = "",
        chart_timeframe: str | None = None,
        live_only: bool = False,
    ) -> dict[str, list[Bar]]:
        """Rebuild 4H/1H current bucket from finer bars; patch 5m/15m last bar."""
        if price <= 0:
            return htf_bars
        out = dict(htf_bars)
        skip = HTF_SKIP_FAST_TICK_UPDATE if live_only else frozenset()
        for tf in ("5m", "15m", "1m", "2m"):
            if tf in skip or tf not in out or not out[tf]:
                continue
            if tf in HTF_LIVE_UPDATE_TFS or tf == chart_timeframe:
                out[tf] = self._update_last_bar(list(out[tf]), price)

        htf_tz = resolve_htf_timezone()
        one_h = out.get("1H", [])
        five_m = out.get("5m", [])
        if "4H" in out:
            out["4H"] = merge_live_candle(
                out["4H"],
                "4H",
                five_m or one_h,
                price,
                meta,
                source_timeframe="5m" if five_m else "1H",
                timezone_name=htf_tz,
            )
            if self._log_data():
                live_4h = out["4H"][-1]
                logger.info(
                    "IBKR live 4H %s: O=%.2f H=%.2f L=%.2f C=%.2f bucket=%s",
                    symbol,
                    live_4h.open,
                    live_4h.high,
                    live_4h.low,
                    live_4h.close,
                    live_4h.timestamp.isoformat(),
                )
        if "1H" in out:
            out["1H"] = merge_live_candle(
                out["1H"],
                "1H",
                five_m or one_h,
                price,
                meta,
                source_timeframe="5m" if five_m else "1H",
                timezone_name=htf_tz,
            )
        return out

    def _fetch_daily_bars(self, symbol: str) -> list[Bar]:
        cached = self._daily_cache.get(symbol)
        ttl = self.settings.ibkr.historical_cache_sec * 4
        if cached and time.time() - cached[0] < ttl:
            return cached[1]

        contract = self._get_contract(symbol)
        raw = self._ib.reqHistoricalData(
            contract,
            endDateTime="",
            durationStr="2 M",
            barSizeSetting="1 day",
            whatToShow="TRADES",
            useRTH=True,
            formatDate=1,
        )
        bars = self._raw_to_bars(raw)
        self._daily_cache[symbol] = (time.time(), bars)
        self._log_bars("daily", symbol, "1d", bars)
        return bars

    def _fetch_intraday_bars(self, symbol: str) -> list[Bar]:
        cached = self._intraday_cache.get(symbol)
        ttl = self.settings.ibkr.historical_cache_sec
        if cached and time.time() - cached[0] < ttl:
            return cached[1]

        contract = self._get_contract(symbol)
        raw = self._ib.reqHistoricalData(
            contract,
            endDateTime="",
            durationStr="1 D",
            barSizeSetting="1 min",
            whatToShow="TRADES",
            useRTH=False,
            formatDate=1,
        )
        bars = self._raw_to_bars(raw)
        self._intraday_cache[symbol] = (time.time(), bars)
        self._log_bars("intraday", symbol, "1m", bars)
        return bars

    def _fetch_historical_ticks(self, symbol: str, meta: InstrumentMetadata) -> list[Tick]:
        if symbol in self._historical_ticks_loaded:
            return []

        try:
            contract = self._get_contract(symbol)
            end = datetime.now(timezone.utc)
            start = end - timedelta(hours=8)
            raw_ticks = self._ib.reqHistoricalTicks(
                contract,
                start,
                end,
                1000,
                "TRADES",
                useRth=False,
            )
            ticks: list[Tick] = []
            for rt in raw_ticks:
                ts = rt.time if rt.time.tzinfo else rt.time.replace(tzinfo=timezone.utc)
                ticks.append(
                    Tick(
                        timestamp=ts,
                        price=meta.round_to_tick(rt.price),
                        size=float(rt.size),
                        side="unknown",
                    )
                )
            self._historical_ticks_loaded.add(symbol)
            if self._log_data():
                if ticks:
                    first, last = ticks[0], ticks[-1]
                    logger.info(
                        "IBKR historical ticks %s: count=%d range=%s..%s price=%.2f..%.2f",
                        symbol,
                        len(ticks),
                        first.timestamp.isoformat(),
                        last.timestamp.isoformat(),
                        first.price,
                        last.price,
                    )
                else:
                    logger.info("IBKR historical ticks %s: 0 ticks received", symbol)
            return ticks
        except Exception as exc:
            logger.debug("Historical ticks unavailable for %s: %s", symbol, exc)
            self._historical_ticks_loaded.add(symbol)
            return []

    def _orderflow_metrics(
        self,
        symbol: str,
        aggregator: SessionTickAggregator,
        processor: TickProcessor,
        bars: list[Bar],
        timeframe: str,
    ):
        """Order flow for the chart timeframe: bar delta + cum delta over loaded bars."""
        from orderflowdash.data.tick_processor import metrics_for_timeframe

        del symbol
        session_ticks = list(aggregator.ticks())
        if len(session_ticks) < 10:
            session_ticks = list(session_ticks) + list(processor.metrics().recent_ticks)

        metrics = metrics_for_timeframe(session_ticks, timeframe, bars)
        if metrics.buy_volume + metrics.sell_volume > 0:
            return metrics

        if bars:
            from orderflowdash.data.tick_processor import (
                bar_buy_sell_delta,
                cumulative_delta_from_bars,
            )

            buy, sell, delta = bar_buy_sell_delta(bars[-1])
            if buy + sell > 0:
                metrics.buy_volume = buy
                metrics.sell_volume = sell
                metrics.delta = delta
                metrics.cumulative_delta = cumulative_delta_from_bars(bars)
                metrics.trade_count = max(1, int(buy + sell))
                metrics.avg_trade_size = (buy + sell) / metrics.trade_count
                return metrics

        return metrics_for_timeframe(
            classify_ticks_tick_rule(processor.metrics().recent_ticks),
            timeframe,
            bars,
            min_ticks=1,
        )

    def _ingest_ticker_ticks(self, symbol: str, ticker, meta: InstrumentMetadata) -> None:
        processor = self._processors.setdefault(symbol, TickProcessor())
        aggregator = self._get_aggregator(symbol)
        bid = ticker.bid if ticker.bid and ticker.bid > 0 else None
        ask = ticker.ask if ticker.ask and ticker.ask > 0 else None
        processor.update_quote(bid, ask)

        sym = symbol.upper()
        if ticker.last and ticker.lastSize and ticker.lastSize > 0:
            last_time = getattr(ticker, "time", None)
            fp = (meta.round_to_tick(ticker.last), int(ticker.lastSize), last_time)
            if fp != self._last_trade_fp.get(sym):
                self._last_trade_fp[sym] = fp
                ts = last_time if isinstance(last_time, datetime) else datetime.now(timezone.utc)
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                tick = processor.add_trade(ts, ticker.last, float(ticker.lastSize), bid, ask)
                aggregator.add(tick)
                if self._log_data():
                    logger.info(
                        "IBKR trade %s: price=%s size=%s bid=%s ask=%s side=%s",
                        symbol,
                        ticker.last,
                        ticker.lastSize,
                        bid,
                        ask,
                        tick.side,
                    )

        tick_by_tick = getattr(ticker, "tickByTicks", None) or []
        seen = self._tbt_seen.setdefault(sym, set())
        ingested = 0
        for tbt in tick_by_tick[-100:]:
            tick_type = getattr(tbt, "tickType", "") or type(tbt).__name__
            if "Last" not in str(tick_type):
                continue
            price = getattr(tbt, "price", None)
            size = getattr(tbt, "size", None)
            if not price or not size:
                continue
            ts = getattr(tbt, "time", None) or datetime.now(timezone.utc)
            if not isinstance(ts, datetime):
                ts = datetime.now(timezone.utc)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            fp = (ts.isoformat(), meta.round_to_tick(price), int(size))
            if fp in seen:
                continue
            seen.add(fp)
            if len(seen) > self._tbt_seen_max:
                seen.clear()
            tick = processor.add_trade(ts, price, float(size), bid, ask)
            aggregator.add(tick)
            ingested += 1
            if self._log_data():
                logger.info(
                    "IBKR tick-by-tick %s: price=%s size=%s side=%s",
                    symbol,
                    price,
                    size,
                    tick.side,
                )

        if ingested and self._log_data():
            logger.debug("IBKR tick-by-tick %s: ingested %d new ticks (batch)", symbol, ingested)

    def _build_volume_profile(
        self,
        symbol: str,
        meta: InstrumentMetadata,
        intraday: list[Bar],
        bars: list[Bar],
        *,
        allow_historical_load: bool = True,
    ) -> tuple[VolumeProfileResult | None, str]:
        aggregator = self._get_aggregator(symbol)
        min_ticks = self.settings.volume_profile.min_ticks_for_profile

        if allow_historical_load and len(aggregator) < min_ticks:
            historical = self._fetch_historical_ticks(symbol, meta)
            if historical:
                classified = classify_ticks_tick_rule(historical)
                aggregator.merge_historical(classified)

        session_ticks = aggregator.ticks()
        if len(session_ticks) >= min_ticks:
            vp = self.volume_engine.from_ticks(session_ticks, meta.tick_size)
            if vp:
                return vp, "ticks"

        vp = self.volume_engine.from_bars(intraday or bars, meta.tick_size)
        return vp, "bars"

    def build_snapshot(self, symbol: str, timeframe: str, *, full: bool = True):
        _ensure_event_loop()
        with self._ib_lock:
            cache_key = f"{symbol}:{timeframe}"
            if not full:
                cached = self._live_snapshot_cache.get(cache_key)
                if cached is not None:
                    return self._fast_update_snapshot(cached, symbol, timeframe)
            snap = self._build_snapshot_unlocked(symbol, timeframe)
            self._live_snapshot_cache[cache_key] = snap
            return snap

    def _update_last_bar(self, bars: list[Bar], price: float) -> list[Bar]:
        if not bars or price <= 0:
            return bars
        last = bars[-1]
        updated = Bar(
            timestamp=last.timestamp,
            open=last.open,
            high=max(last.high, price),
            low=min(last.low, price),
            close=price,
            volume=last.volume,
        )
        return [*bars[:-1], updated]

    def _fast_update_snapshot(
        self, base: MarketSnapshot, symbol: str, timeframe: str
    ) -> MarketSnapshot:
        if not self.reconnect_if_needed():
            raise ConnectionError("IBKR not connected")

        meta = self.registry.get(symbol)
        ticker = self._subscribe_market_data(symbol)
        self._ingest_ticker_ticks(symbol, ticker, meta)

        bid = ticker.bid if ticker.bid and ticker.bid > 0 else None
        ask = ticker.ask if ticker.ask and ticker.ask > 0 else None
        last = ticker.last if ticker.last and ticker.last > 0 else None
        price = last or ((bid + ask) / 2 if bid and ask else base.current_price)
        price = meta.round_to_tick(price)

        bars = self._update_last_bar(list(base.bars), price)
        htf_bars = dict(base.htf_bars)
        if not htf_bars or time.time() - self._htf_cache.get(symbol, (0, {}))[0] >= max(
            5.0, float(self.settings.worker.analysis_interval_sec)
        ):
            htf_bars = dict(self._fetch_htf_bars(symbol))
        htf_bars = self._refresh_live_htf_candles(
            htf_bars,
            price,
            meta,
            symbol=symbol,
            chart_timeframe=timeframe,
            live_only=True,
        )
        aggregator = self._get_aggregator(symbol)
        processor = self._processors[symbol]
        of_metrics = self._orderflow_metrics(
            symbol, aggregator, processor, bars, timeframe
        )

        session_ticks = aggregator.ticks()
        vwap = compute_vwap_from_ticks(session_ticks) if len(session_ticks) >= 50 else base.vwap

        vp, vp_source = self._build_volume_profile(
            symbol,
            meta,
            [],
            bars,
            allow_historical_load=False,
        )
        poc = vp.poc if vp else base.poc
        vah = vp.vah if vp else base.vah
        val = vp.val if vp else base.val
        hvn = vp.hvn_levels if vp else base.hvn_levels
        lvn = vp.lvn_levels if vp else base.lvn_levels

        if self._log_data():
            logger.debug(
                "IBKR fast snapshot %s/%s: price=%.2f delta=%.0f trades=%d",
                symbol,
                timeframe,
                price,
                of_metrics.delta,
                of_metrics.trade_count,
            )

        return dataclasses.replace(
            base,
            symbol=symbol,
            timeframe=timeframe,
            current_price=price,
            timestamp=datetime.now(timezone.utc),
            vwap=meta.round_to_tick(vwap) if vwap else base.vwap,
            poc=meta.round_to_tick(poc) if poc else base.poc,
            vah=meta.round_to_tick(vah) if vah else base.vah,
            val=meta.round_to_tick(val) if val else base.val,
            hvn_levels=[meta.round_to_tick(p) for p in hvn],
            lvn_levels=[meta.round_to_tick(p) for p in lvn],
            bid=bid,
            ask=ask,
            buy_volume=of_metrics.buy_volume,
            sell_volume=of_metrics.sell_volume,
            delta=of_metrics.delta,
            cumulative_delta=of_metrics.cumulative_delta,
            trade_count=of_metrics.trade_count,
            avg_trade_size=of_metrics.avg_trade_size,
            bars=bars,
            htf_bars=htf_bars,
            recent_ticks=of_metrics.recent_ticks,
            volume_profile_source=vp_source,
            connected=True,
            data_source="ibkr",
        )

    def _build_snapshot_unlocked(self, symbol: str, timeframe: str):
        from orderflowdash.data.market_state import MarketSnapshot

        if not self.reconnect_if_needed():
            raise ConnectionError("IBKR not connected")

        meta = self.registry.get(symbol)
        sym = symbol.upper()
        had_ticker = sym in self._tickers
        ticker = self._subscribe_market_data(symbol)
        if not had_ticker:
            self._ib.sleep(0.15)
        else:
            self._ib.sleep(0.05)
        self._ingest_ticker_ticks(symbol, ticker, meta)
        self._log_quote(symbol, ticker)

        bars = self._fetch_bars(symbol, timeframe)
        htf_bars = dict(self._fetch_htf_bars(symbol))
        daily = self._fetch_daily_bars(symbol)
        intraday = self._fetch_intraday_bars(symbol)
        session_levels = self.session_store.update_from_bars(symbol, daily, intraday, daily[-5:])

        processor = self._processors[symbol]
        aggregator = self._get_aggregator(symbol)
        of_metrics = self._orderflow_metrics(
            symbol, aggregator, processor, bars, timeframe
        )

        bid = ticker.bid if ticker.bid and ticker.bid > 0 else None
        ask = ticker.ask if ticker.ask and ticker.ask > 0 else None
        last = ticker.last if ticker.last and ticker.last > 0 else None
        price = last or ((bid + ask) / 2 if bid and ask else bars[-1].close if bars else 0.0)
        price = meta.round_to_tick(price)

        htf_bars["Daily"] = self._merge_session_into_daily(
            htf_bars.get("Daily", []),
            session_high=session_levels.session_high,
            session_low=session_levels.session_low,
            current_price=price,
            intraday=intraday,
            meta=meta,
        )
        htf_bars = self._refresh_live_htf_candles(htf_bars, price, meta, symbol=symbol)

        aggregator = self._get_aggregator(symbol)
        session_ticks = aggregator.ticks()
        vwap = compute_vwap_from_ticks(session_ticks) if len(session_ticks) >= 50 else None
        if vwap is None:
            vwap = compute_vwap(intraday)

        vp, vp_source = self._build_volume_profile(symbol, meta, intraday, bars)
        poc = vp.poc if vp else None
        vah = vp.vah if vp else None
        val = vp.val if vp else None
        hvn = vp.hvn_levels if vp else []
        lvn = vp.lvn_levels if vp else []

        if not of_metrics.trade_count and bars:
            from orderflowdash.data.tick_processor import (
                bar_buy_sell_delta,
                cumulative_delta_from_bars,
            )

            buy, sell, delta = bar_buy_sell_delta(bars[-1])
            of_metrics.buy_volume = buy
            of_metrics.sell_volume = sell
            of_metrics.delta = delta
            of_metrics.cumulative_delta = cumulative_delta_from_bars(bars)
            of_metrics.trade_count = max(1, int(buy + sell))
            of_metrics.avg_trade_size = (buy + sell) / of_metrics.trade_count

        if self._log_data():
            logger.info(
                "IBKR snapshot %s/%s: price=%.2f bid=%s ask=%s bars=%d "
                "delta=%.0f trades=%d session_ticks=%d vp=%s",
                symbol,
                timeframe,
                price,
                bid,
                ask,
                len(bars),
                of_metrics.delta,
                of_metrics.trade_count,
                len(session_ticks),
                vp_source,
            )

        return MarketSnapshot(
            symbol=symbol,
            timeframe=timeframe,
            current_price=price,
            timestamp=datetime.now(timezone.utc),
            pdh=session_levels.pdh,
            pdl=session_levels.pdl,
            pdc=session_levels.pdc,
            onh=session_levels.onh,
            onl=session_levels.onl,
            vwap=meta.round_to_tick(vwap) if vwap else None,
            poc=meta.round_to_tick(poc) if poc else None,
            vah=meta.round_to_tick(vah) if vah else None,
            val=meta.round_to_tick(val) if val else None,
            weekly_high=session_levels.weekly_high,
            weekly_low=session_levels.weekly_low,
            session_high=session_levels.session_high,
            session_low=session_levels.session_low,
            hvn_levels=[meta.round_to_tick(p) for p in hvn],
            lvn_levels=[meta.round_to_tick(p) for p in lvn],
            bid=bid,
            ask=ask,
            buy_volume=of_metrics.buy_volume,
            sell_volume=of_metrics.sell_volume,
            delta=of_metrics.delta,
            cumulative_delta=of_metrics.cumulative_delta,
            trade_count=of_metrics.trade_count,
            avg_trade_size=of_metrics.avg_trade_size,
            bars=bars,
            htf_bars=htf_bars,
            recent_ticks=of_metrics.recent_ticks,
            volume_profile_source=vp_source,
            connected=True,
            data_source="ibkr",
        )
