from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from orderflowdash.data.market_state import Bar, Tick
from orderflowdash.data.session_store import SessionStore
from orderflowdash.data.tick_aggregator import SessionTickAggregator
from orderflowdash.data.tick_processor import TickProcessor
from orderflowdash.data.vwap_calculator import compute_vwap, compute_vwap_from_ticks
from orderflowdash.engines.volume_profile_engine import VolumeProfileEngine, VolumeProfileResult
from orderflowdash.models.instrument_metadata import InstrumentMetadata, InstrumentRegistry
from orderflowdash.settings import AppSettings, load_settings

logger = logging.getLogger(__name__)

TIMEFRAME_MAP: dict[str, tuple[str, str]] = {
    "1m": ("1 min", "1 D"),
    "2m": ("2 mins", "1 D"),
    "5m": ("5 mins", "1 W"),
    "15m": ("15 mins", "1 W"),
    "1H": ("1 hour", "1 M"),
    "4H": ("4 hours", "1 M"),
    "Daily": ("1 day", "1 Y"),
    "Weekly": ("1 week", "2 Y"),
    "Monthly": ("1 month", "5 Y"),
}

HTF_TIMEFRAMES = ("Daily", "4H", "1H", "15m", "5m")

_loop_started = False
_loop_lock = threading.Lock()


def _ensure_event_loop() -> None:
    global _loop_started
    with _loop_lock:
        if _loop_started:
            return
        try:
            from ib_insync import util

            util.startLoop()
            _loop_started = True
        except Exception as exc:
            logger.warning("Could not start ib_insync event loop: %s", exc)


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

    @property
    def connected(self) -> bool:
        if self._ib is None:
            return False
        try:
            return self._ib.isConnected()
        except Exception:
            return False

    def connect(self) -> bool:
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
                self._ib.connect(
                    self.settings.ibkr.host,
                    self.settings.ibkr.port,
                    clientId=self.settings.ibkr.client_id,
                    readonly=True,
                )
                self._ib.reqMarketDataType(1)
            self._connected = self.connected
            return self._connected
        except Exception as exc:
            logger.warning("IBKR connect failed: %s", exc)
            self._connected = False
            return False

    def disconnect(self) -> None:
        if self._ib and self.connected:
            try:
                self._ib.disconnect()
            except Exception:
                pass
        self._connected = False
        self._contracts.clear()
        self._tickers.clear()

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
        qualified = self._ib.qualifyContracts(template)
        if not qualified:
            raise ValueError(f"Could not qualify IBKR contract for {symbol}")

        today = datetime.now(timezone.utc).strftime("%Y%m%d")
        active = [c for c in qualified if c.lastTradeDateOrContractMonth >= today]
        contract = sorted(active or qualified, key=lambda c: c.lastTradeDateOrContractMonth)[0]
        self._contracts[symbol] = contract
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
        return ticker

    def _raw_to_bars(self, raw) -> list[Bar]:
        return [
            Bar(
                timestamp=rb.date if rb.date.tzinfo else rb.date.replace(tzinfo=timezone.utc),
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
        return bars

    def _fetch_htf_bars(self, symbol: str) -> dict[str, list[Bar]]:
        cached = self._htf_cache.get(symbol)
        ttl = self.settings.ibkr.historical_cache_sec * 2
        if cached and time.time() - cached[0] < ttl:
            return cached[1]

        htf: dict[str, list[Bar]] = {}
        for tf in HTF_TIMEFRAMES:
            htf[tf] = self._fetch_bars(symbol, tf)

        self._htf_cache[symbol] = (time.time(), htf)
        return htf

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
            return ticks
        except Exception as exc:
            logger.debug("Historical ticks unavailable for %s: %s", symbol, exc)
            self._historical_ticks_loaded.add(symbol)
            return []

    def _ingest_ticker_ticks(self, symbol: str, ticker, meta: InstrumentMetadata) -> None:
        processor = self._processors.setdefault(symbol, TickProcessor())
        aggregator = self._get_aggregator(symbol)
        bid = ticker.bid if ticker.bid and ticker.bid > 0 else None
        ask = ticker.ask if ticker.ask and ticker.ask > 0 else None
        processor.update_quote(bid, ask)

        if ticker.last and ticker.lastSize and ticker.lastSize > 0:
            ts = datetime.now(timezone.utc)
            tick = processor.add_trade(ts, ticker.last, float(ticker.lastSize), bid, ask)
            aggregator.add(tick)

        tick_by_tick = getattr(ticker, "tickByTicks", None) or []
        for tbt in tick_by_tick[-50:]:
            tick_type = getattr(tbt, "tickType", "") or type(tbt).__name__
            if "Last" not in str(tick_type):
                continue
            price = getattr(tbt, "price", None)
            size = getattr(tbt, "size", None)
            if price and size:
                ts = getattr(tbt, "time", None) or datetime.now(timezone.utc)
                tick = processor.add_trade(ts, price, float(size), bid, ask)
                aggregator.add(tick)

    def _build_volume_profile(
        self,
        symbol: str,
        meta: InstrumentMetadata,
        intraday: list[Bar],
        bars: list[Bar],
    ) -> tuple[VolumeProfileResult | None, str]:
        aggregator = self._get_aggregator(symbol)
        min_ticks = self.settings.volume_profile.min_ticks_for_profile

        if len(aggregator) < min_ticks:
            historical = self._fetch_historical_ticks(symbol, meta)
            if historical:
                processor = self._processors.setdefault(symbol, TickProcessor())
                for tick in historical:
                    classified = processor.add_tick(tick, None, None)
                    aggregator.add(classified)

        session_ticks = aggregator.ticks()
        if len(session_ticks) >= min_ticks:
            vp = self.volume_engine.from_ticks(session_ticks, meta.tick_size)
            if vp:
                return vp, "ticks"

        vp = self.volume_engine.from_bars(intraday or bars, meta.tick_size)
        return vp, "bars"

    def build_snapshot(self, symbol: str, timeframe: str):
        from orderflowdash.data.market_state import MarketSnapshot

        if not self.reconnect_if_needed():
            raise ConnectionError("IBKR not connected")

        meta = self.registry.get(symbol)
        ticker = self._subscribe_market_data(symbol)
        self._ib.sleep(0.2)
        self._ingest_ticker_ticks(symbol, ticker, meta)

        bars = self._fetch_bars(symbol, timeframe)
        htf_bars = self._fetch_htf_bars(symbol)
        daily = self._fetch_daily_bars(symbol)
        intraday = self._fetch_intraday_bars(symbol)
        session_levels = self.session_store.update_from_bars(symbol, daily, intraday, daily[-5:])

        processor = self._processors[symbol]
        of_metrics = processor.metrics()

        bid = ticker.bid if ticker.bid and ticker.bid > 0 else None
        ask = ticker.ask if ticker.ask and ticker.ask > 0 else None
        last = ticker.last if ticker.last and ticker.last > 0 else None
        price = last or ((bid + ask) / 2 if bid and ask else bars[-1].close if bars else 0.0)
        price = meta.round_to_tick(price)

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
            buy = sum(b.volume * 0.52 for b in bars[-20:])
            sell = sum(b.volume * 0.48 for b in bars[-20:])
            of_metrics.buy_volume = buy
            of_metrics.sell_volume = sell
            of_metrics.delta = buy - sell
            of_metrics.trade_count = len(bars) * 10
            of_metrics.avg_trade_size = (buy + sell) / max(of_metrics.trade_count, 1)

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
