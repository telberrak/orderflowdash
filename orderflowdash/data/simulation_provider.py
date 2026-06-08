"""Simulation mode — replay ticks from PostgreSQL through the analysis pipeline."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from orderflowdash.data.bar_builder import (
    build_bars_from_ticks,
    build_htf_bars_from_ticks,
    session_ohlc,
)
from orderflowdash.data.market_state import Bar, MarketSnapshot, Tick
from orderflowdash.data.overnight_session import build_overnight_session
from orderflowdash.data.postgres_tick_store import PostgresTickStore, TickRange, TickRange
from orderflowdash.data.tick_processor import TickProcessor
from orderflowdash.data.vwap_calculator import compute_vwap_from_ticks
from orderflowdash.engines.volume_profile_engine import VolumeProfileEngine
from orderflowdash.models.instrument_metadata import InstrumentMetadata, InstrumentRegistry
from orderflowdash.settings import AppSettings, SimulationSettings, load_settings

logger = logging.getLogger(__name__)

HTF_TIMEFRAMES = ("Daily", "4H", "1H", "15m", "5m")


@dataclass
class SimulationStatus:
    symbol: str
    playing: bool
    cursor: int
    total_ticks: int
    progress_pct: float
    sim_time: datetime | None
    start: datetime | None
    end: datetime | None
    connected: bool
    message: str = ""


@dataclass
class _SymbolReplay:
    ticks: list[Tick] = field(default_factory=list)
    cursor: int = 0
    tick_range: TickRange | None = None
    prior_day_ticks: list[Tick] = field(default_factory=list)
    processor: TickProcessor = field(default_factory=TickProcessor)
    last_bid: float | None = None
    last_ask: float | None = None


class SimulationProvider:
    """Replay historical ticks from PostgreSQL as if they were live."""

    def __init__(
        self,
        registry: InstrumentRegistry | None = None,
        settings: AppSettings | None = None,
        store: PostgresTickStore | None = None,
    ) -> None:
        self.registry = registry or InstrumentRegistry.from_yaml()
        self.settings = settings or load_settings()
        self.sim = self.settings.simulation
        self.store = store or PostgresTickStore(
            self.settings.postgres, self.settings.ticks_table
        )
        self.volume_engine = VolumeProfileEngine(
            value_area_pct=self.settings.volume_profile.value_area_pct
        )
        self._replays: dict[str, _SymbolReplay] = {}
        self._playing = False
        self._speed_multiplier = 1

    @property
    def connected(self) -> bool:
        return self.store.connected

    def connect(self) -> bool:
        return self.store.connect()

    def disconnect(self) -> None:
        self.store.disconnect()

    def set_playing(self, playing: bool) -> None:
        self._playing = playing

    def set_speed_multiplier(self, multiplier: int) -> None:
        self._speed_multiplier = max(1, int(multiplier))

    def fast_forward(self, symbol: str, batches: int = 5) -> None:
        replay = self._replays.get(symbol.upper())
        if not replay or not replay.ticks:
            return
        step = (self.sim.ticks_per_step or 50) * self._speed_multiplier * batches
        replay.cursor = min(replay.cursor + step, len(replay.ticks))

    def reset(
        self,
        symbol: str,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> SimulationStatus:
        if not self.store.connected and not self.connect():
            return SimulationStatus(
                symbol=symbol,
                playing=False,
                cursor=0,
                total_ticks=0,
                progress_pct=0.0,
                sim_time=None,
                start=None,
                end=None,
                connected=False,
                message="PostgreSQL connection failed",
            )

        start = start or self._parse_dt(self.sim.start_time)
        end = end or self._parse_dt(self.sim.end_time)

        tick_range = self.store.get_range(symbol, start, end)
        if tick_range.count == 0:
            return SimulationStatus(
                symbol=symbol,
                playing=False,
                cursor=0,
                total_ticks=0,
                progress_pct=0.0,
                sim_time=None,
                start=tick_range.start,
                end=tick_range.end,
                connected=True,
                message=f"No ticks found for {symbol}",
            )

        load_start = start or tick_range.start
        load_end = end or tick_range.end
        ticks = self.store.fetch_ticks(
            symbol,
            start=load_start,
            end=load_end,
            limit=self.sim.max_ticks_load,
        )

        replay = _SymbolReplay(ticks=ticks, cursor=0, tick_range=tick_range)
        replay.processor.reset_session()

        if ticks:
            sim_day = _ensure_utc(ticks[0].timestamp).date()
            prior_day = sim_day - timedelta(days=1)
            replay.prior_day_ticks = self.store.fetch_ticks_for_day(symbol, prior_day)

        self._replays[symbol.upper()] = replay
        self._playing = False

        return self.get_status(symbol)

    def reset_all(self, symbols: list[str]) -> dict[str, SimulationStatus]:
        return {symbol.upper(): self.reset(symbol) for symbol in symbols}

    def step(self, symbol: str, ticks_per_step: int | None = None) -> None:
        replay = self._replays.get(symbol.upper())
        if not replay or not replay.ticks:
            return

        step = ticks_per_step or self.sim.ticks_per_step
        step = step * self._speed_multiplier
        replay.cursor = min(replay.cursor + step, len(replay.ticks))

    def get_status(self, symbol: str) -> SimulationStatus:
        replay = self._replays.get(symbol.upper())
        if not replay or not replay.tick_range:
            return SimulationStatus(
                symbol=symbol,
                playing=self._playing,
                cursor=0,
                total_ticks=0,
                progress_pct=0.0,
                sim_time=None,
                start=None,
                end=None,
                connected=self.store.connected,
                message="Simulation not loaded — press Reset",
            )

        total = len(replay.ticks)
        cursor = replay.cursor
        sim_time = replay.ticks[cursor - 1].timestamp if cursor > 0 else None
        pct = (cursor / total * 100) if total else 0.0

        return SimulationStatus(
            symbol=symbol.upper(),
            playing=self._playing,
            cursor=cursor,
            total_ticks=total,
            progress_pct=round(pct, 1),
            sim_time=sim_time,
            start=replay.tick_range.start,
            end=replay.tick_range.end,
            connected=self.store.connected,
            message="Complete" if cursor >= total else "Running",
        )

    def advance_if_playing(self, symbol: str) -> None:
        if self._playing:
            self.step(symbol)

    def get_snapshot(self, symbol: str, timeframe: str) -> MarketSnapshot:
        symbol = symbol.upper()
        meta = self.registry.get(symbol)

        if symbol not in self._replays:
            status = self.reset(symbol)
            if status.total_ticks == 0:
                return self._empty_snapshot(symbol, timeframe, status.message)

        self.advance_if_playing(symbol)
        replay = self._replays[symbol]

        if not replay.ticks:
            return self._empty_snapshot(symbol, timeframe, "No ticks loaded")

        cursor = max(replay.cursor, 1)
        window = replay.ticks[:cursor]
        last = window[-1]
        price = meta.round_to_tick(last.price)

        bid = replay.last_bid
        ask = replay.last_ask
        spread = meta.tick_size
        if bid is None:
            bid = meta.round_to_tick(price - spread)
        if ask is None:
            ask = meta.round_to_tick(price + spread)

        for tick in window[max(0, cursor - 50) : cursor]:
            replay.processor.add_trade(tick.timestamp, tick.price, tick.size, bid, ask)

        from orderflowdash.data.tick_processor import metrics_for_timeframe

        session_ticks = window
        bars = build_bars_from_ticks(window, timeframe, meta)
        of = metrics_for_timeframe(session_ticks, timeframe, bars)
        vwap = compute_vwap_from_ticks(session_ticks)
        vp = self.volume_engine.from_ticks(session_ticks, meta.tick_size)
        vp_source = "ticks" if vp else "bars"

        intraday_bars = build_bars_from_ticks(window, "1m", meta)
        htf_bars = build_htf_bars_from_ticks(window, meta, HTF_TIMEFRAMES)

        if not vp and intraday_bars:
            vp = self.volume_engine.from_bars(intraday_bars, meta.tick_size)
            vp_source = "bars"

        poc = meta.round_to_tick(vp.poc) if vp else price
        vah = meta.round_to_tick(vp.vah) if vp else None
        val = meta.round_to_tick(vp.val) if vp else None

        sess_high, sess_low = session_ohlc(window)
        pdh, pdl, pdc = self._prior_day_levels(replay.prior_day_ticks, meta)
        onh, onl = self._overnight_levels(intraday_bars, meta)
        overnight_session = build_overnight_session(
            bars=intraday_bars,
            ticks=window,
            settings=self.settings.session,
        )

        sim_time = _ensure_utc(last.timestamp)

        return MarketSnapshot(
            symbol=symbol,
            timeframe=timeframe,
            current_price=price,
            timestamp=sim_time,
            pdh=pdh,
            pdl=pdl,
            pdc=pdc,
            onh=onh,
            onl=onl,
            overnight_session=overnight_session,
            vwap=meta.round_to_tick(vwap) if vwap else None,
            poc=poc,
            vah=vah,
            val=val,
            weekly_high=sess_high,
            weekly_low=sess_low,
            session_high=sess_high,
            session_low=sess_low,
            hvn_levels=[meta.round_to_tick(p) for p in (vp.hvn_levels if vp else [])],
            lvn_levels=[meta.round_to_tick(p) for p in (vp.lvn_levels if vp else [])],
            bid=bid,
            ask=ask,
            buy_volume=of.buy_volume,
            sell_volume=of.sell_volume,
            delta=of.delta,
            cumulative_delta=of.cumulative_delta,
            trade_count=of.trade_count,
            avg_trade_size=of.avg_trade_size,
            bars=bars,
            htf_bars=htf_bars,
            recent_ticks=window[-100:],
            volume_profile_source=vp_source,
            connected=self.store.connected,
            data_source="simulation",
        )

    def _prior_day_levels(
        self, prior_ticks: list[Tick], meta: InstrumentMetadata
    ) -> tuple[float | None, float | None, float | None]:
        if not prior_ticks:
            return None, None, None
        high, low = session_ohlc(prior_ticks)
        close = meta.round_to_tick(prior_ticks[-1].price)
        return (
            meta.round_to_tick(high) if high else None,
            meta.round_to_tick(low) if low else None,
            close,
        )

    def _overnight_levels(
        self, intraday_bars: list[Bar], meta: InstrumentMetadata
    ) -> tuple[float | None, float | None]:
        if not intraday_bars:
            return None, None
        rth_hour = self.settings.session.rth_start_hour_et
        rth_min = self.settings.session.rth_start_minute_et
        overnight = [
            b
            for b in intraday_bars
            if b.timestamp.hour < rth_hour
            or (b.timestamp.hour == rth_hour and b.timestamp.minute < rth_min)
        ]
        if not overnight:
            return None, None
        return max(b.high for b in overnight), min(b.low for b in overnight)

    def _parse_dt(self, value: str | None) -> datetime | None:
        if not value:
            return None
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return _ensure_utc(dt)

    def _empty_snapshot(self, symbol: str, timeframe: str, message: str) -> MarketSnapshot:
        pg_ok = self.store.connected
        return MarketSnapshot(
            symbol=symbol,
            timeframe=timeframe,
            current_price=0.0,
            connected=pg_ok,
            data_source=f"simulation ({message})" if pg_ok else "simulation (PostgreSQL offline)",
        )


def _ensure_utc(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc)
