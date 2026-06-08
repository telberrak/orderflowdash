from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from typing import Callable

from orderflowdash.data.overnight_session import build_overnight_session
from orderflowdash.data.market_state import Bar, MarketSnapshot, Tick, normalize_snapshot
from orderflowdash.data.market_state_store import MarketStateEntry, MarketStateStore, WorkerHealth
from orderflowdash.data.data_worker import DataWorker, WorkerSubscription
from orderflowdash.data.session_store import SessionStore
from orderflowdash.data.simulation_provider import SimulationStatus
from orderflowdash.data.snapshot_fetcher import SnapshotFetcher
from orderflowdash.data.tick_aggregator import SessionTickAggregator
from orderflowdash.data.tick_processor import TickProcessor
from orderflowdash.data.vwap_calculator import compute_vwap, compute_vwap_from_ticks
from orderflowdash.engines.pipeline import AnalysisBundle, AnalysisPipeline
from orderflowdash.engines.volume_profile_engine import VolumeProfileEngine
from orderflowdash.models.data_mode import DataMode
from orderflowdash.models.instrument_metadata import InstrumentMetadata, InstrumentRegistry
from orderflowdash.models.watchlist import WatchlistConfig, WatchlistEntry
from orderflowdash.settings import AppSettings, load_settings

WATCHLIST_STALE_SEC = 10.0

HTF_TIMEFRAMES = ("Daily", "4H", "1H", "15m", "5m")


class MockDataProvider:
    """Generates realistic mock market data using volume profile and session logic."""

    BASE_PRICES: dict[str, float] = {
        "ES": 5200.0,
        "MES": 5200.0,
        "NQ": 18500.0,
        "MNQ": 18500.0,
        "RTY": 2100.0,
        "CL": 78.50,
        "GC": 2350.0,
        "ZN": 110.0,
        "6E": 1.0850,
    }

    def __init__(
        self,
        registry: InstrumentRegistry | None = None,
        settings: AppSettings | None = None,
    ) -> None:
        self.registry = registry or InstrumentRegistry.from_yaml()
        self.settings = settings or load_settings()
        self.session_store = SessionStore()
        self.volume_engine = VolumeProfileEngine(
            value_area_pct=self.settings.volume_profile.value_area_pct
        )
        self._seed = random.Random(42)
        self._processors: dict[str, TickProcessor] = {}
        self._aggregators: dict[str, SessionTickAggregator] = {}

    def reset_symbol(self, symbol: str) -> None:
        sym = symbol.upper()
        self._processors.pop(sym, None)
        self._aggregators.pop(sym, None)

    def _base_price(self, symbol: str) -> float:
        meta = self.registry.get(symbol)
        return self.BASE_PRICES.get(symbol, 100.0) * (meta.tick_size / 0.25)

    def generate_snapshot(self, symbol: str, timeframe: str) -> MarketSnapshot:
        meta = self.registry.get(symbol)
        base = self._base_price(symbol)
        drift = self._seed.uniform(-2, 2) * meta.tick_size * 4
        price = meta.round_to_tick(base + drift)
        spread = meta.tick_size
        bid = meta.round_to_tick(price - spread)
        ask = meta.round_to_tick(price + spread)

        now = datetime.now(timezone.utc)
        bars = self._generate_bars(meta, price, now, timeframe, count=60)
        intraday = self._generate_bars(meta, price, now, "1m", count=120)
        daily = self._generate_daily_bars(meta, price, now, count=10)
        htf_bars = {
            tf: self._generate_bars(meta, price, now, tf, count=40 if tf != "Daily" else 20)
            for tf in HTF_TIMEFRAMES
        }

        session_levels = self.session_store.update_from_bars(symbol, daily, intraday, daily[-5:])

        processor = self._processors.setdefault(symbol, TickProcessor())
        aggregator = self._aggregators.setdefault(
            symbol,
            SessionTickAggregator(symbol, max_ticks=self.settings.volume_profile.max_session_ticks),
        )
        ticks = self._generate_ticks(meta, price, now, bid, ask, count=300)
        for tick in ticks:
            classified = processor.add_tick(tick, bid, ask)
            aggregator.add(classified)
        from orderflowdash.data.tick_processor import metrics_for_timeframe

        of = metrics_for_timeframe(aggregator.ticks(), timeframe, bars)

        overnight_session = build_overnight_session(
            bars=intraday,
            ticks=ticks,
            settings=self.settings.session,
        )

        session_ticks = aggregator.ticks()
        vwap = compute_vwap_from_ticks(session_ticks) if session_ticks else None
        if vwap is None:
            vwap = compute_vwap(intraday)

        min_ticks = self.settings.volume_profile.min_ticks_for_profile
        vp_source = "bars"
        if len(session_ticks) >= min_ticks:
            vp = self.volume_engine.from_ticks(session_ticks, meta.tick_size)
            vp_source = "ticks"
        else:
            vp = self.volume_engine.from_bars(intraday, meta.tick_size)

        poc = meta.round_to_tick(vp.poc) if vp else meta.round_to_tick(price)
        vah = meta.round_to_tick(vp.vah) if vp else poc + meta.points_from_ticks(6)
        val = meta.round_to_tick(vp.val) if vp else poc - meta.points_from_ticks(6)

        return MarketSnapshot(
            symbol=symbol,
            timeframe=timeframe,
            current_price=price,
            timestamp=now,
            pdh=session_levels.pdh or meta.round_to_tick(price + meta.points_from_ticks(20)),
            pdl=session_levels.pdl or meta.round_to_tick(price - meta.points_from_ticks(24)),
            pdc=session_levels.pdc or meta.round_to_tick(price),
            onh=session_levels.onh or meta.round_to_tick(price + meta.points_from_ticks(8)),
            onl=session_levels.onl or meta.round_to_tick(price - meta.points_from_ticks(10)),
            overnight_session=overnight_session,
            vwap=meta.round_to_tick(vwap) if vwap else meta.round_to_tick(price),
            poc=poc,
            vah=vah,
            val=val,
            weekly_high=session_levels.weekly_high or meta.round_to_tick(price + meta.points_from_ticks(40)),
            weekly_low=session_levels.weekly_low or meta.round_to_tick(price - meta.points_from_ticks(45)),
            session_high=session_levels.session_high or max(b.high for b in intraday),
            session_low=session_levels.session_low or min(b.low for b in intraday),
            hvn_levels=[meta.round_to_tick(p) for p in (vp.hvn_levels if vp else [poc])],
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
            recent_ticks=of.recent_ticks,
            volume_profile_source=vp_source,
            connected=True,
            data_source="mock",
        )

    def _bar_minutes(self, timeframe: str) -> int:
        mapping = {
            "1m": 1,
            "2m": 2,
            "5m": 5,
            "15m": 15,
            "1H": 60,
            "4H": 240,
            "Daily": 1440,
            "Weekly": 10080,
            "Monthly": 43200,
        }
        return mapping.get(timeframe, 5)

    def _generate_bars(
        self,
        meta: InstrumentMetadata,
        end_price: float,
        end_time: datetime,
        timeframe: str,
        count: int,
    ) -> list[Bar]:
        bars: list[Bar] = []
        price = end_price
        minutes = self._bar_minutes(timeframe)
        for i in range(count):
            ts = end_time - timedelta(minutes=minutes * (count - i))
            move = self._seed.uniform(-6, 6) * meta.tick_size
            o = meta.round_to_tick(price - move)
            c = meta.round_to_tick(price)
            h = meta.round_to_tick(max(o, c) + abs(self._seed.uniform(0, 4)) * meta.tick_size)
            l = meta.round_to_tick(min(o, c) - abs(self._seed.uniform(0, 4)) * meta.tick_size)
            vol = self._seed.uniform(500, 5000)
            buy = vol * self._seed.uniform(0.35, 0.65)
            bars.append(
                Bar(
                    timestamp=ts,
                    open=o,
                    high=h,
                    low=l,
                    close=c,
                    volume=vol,
                    buy_volume=buy,
                    sell_volume=vol - buy,
                )
            )
            price = o
        return bars

    def _generate_daily_bars(
        self,
        meta: InstrumentMetadata,
        end_price: float,
        end_time: datetime,
        count: int,
    ) -> list[Bar]:
        bars: list[Bar] = []
        price = end_price
        for i in range(count):
            ts = end_time - timedelta(days=count - i)
            move = self._seed.uniform(-20, 20) * meta.tick_size
            o = meta.round_to_tick(price - move)
            c = meta.round_to_tick(price)
            h = meta.round_to_tick(max(o, c) + abs(self._seed.uniform(5, 15)) * meta.tick_size)
            l = meta.round_to_tick(min(o, c) - abs(self._seed.uniform(5, 15)) * meta.tick_size)
            vol = self._seed.uniform(50000, 200000)
            bars.append(Bar(timestamp=ts, open=o, high=h, low=l, close=c, volume=vol))
            price = o
        return bars

    def _generate_ticks(
        self,
        meta: InstrumentMetadata,
        price: float,
        now: datetime,
        bid: float,
        ask: float,
        count: int = 80,
    ) -> list[Tick]:
        ticks: list[Tick] = []
        p = price
        for i in range(count):
            p = meta.round_to_tick(p + self._seed.choice([-1, -1, 0, 1, 1]) * meta.tick_size)
            side = "buy" if p >= ask else "sell" if p <= bid else ("buy" if self._seed.random() > 0.5 else "sell")
            ticks.append(
                Tick(
                    timestamp=now - timedelta(seconds=count - i),
                    price=p,
                    size=self._seed.uniform(1, 20),
                    side=side,
                )
            )
        return ticks


class DataService:
    """Unified data access with background worker and thread-safe state store."""

    def __init__(
        self,
        mode: DataMode = DataMode.LIVE,
        use_ibkr: bool = False,
        settings: AppSettings | None = None,
        store: MarketStateStore | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.registry = InstrumentRegistry.from_yaml()
        self.watchlist = WatchlistConfig.from_yaml()
        self.mode = mode
        self.use_ibkr = use_ibkr and mode == DataMode.LIVE
        self.store = store or MarketStateStore()
        self._fetcher = SnapshotFetcher(
            mode=mode,
            use_ibkr=self.use_ibkr,
            settings=self.settings,
            registry=self.registry,
        )
        self._worker: DataWorker | None = None
        if self.settings.worker.enabled:
            self._worker = DataWorker(
                self.store,
                self._fetcher,
                settings=self.settings,
                registry=self.registry,
            )

    def initialize(self) -> bool:
        # IBKR + worker: connect on the worker thread (ib_insync is not thread-safe).
        if self.use_ibkr and self._worker:
            self._worker.start()
            return True
        connected = self._fetcher.connect()
        if self._worker:
            self._worker.start()
        return connected

    def watchlist_symbols(self, focus_symbol: str) -> list[str]:
        """Poll focus symbol only (watchlist strip removed from UI)."""
        focus = focus_symbol.upper()
        if self.settings.worker.symbols:
            symbols: list[str] = []
            for sym in self.settings.worker.symbols:
                key = sym.upper()
                if key not in symbols:
                    try:
                        self.registry.get(key)
                        symbols.append(key)
                    except KeyError:
                        continue
            if focus not in symbols:
                symbols.insert(0, focus)
            return symbols or [focus]
        return [focus]

    def update_subscription(self, symbol: str, timeframe: str) -> None:
        if not self._worker:
            return
        symbols = self.watchlist_symbols(symbol)
        subs = [WorkerSubscription(symbol=s, timeframe=timeframe) for s in symbols]
        self._worker.set_subscriptions(subs)

    def set_alerts_enabled(self, enabled: bool) -> None:
        if self._worker:
            self._worker.set_alerts_enabled(enabled)

    def get_entry(self, symbol: str, timeframe: str) -> MarketStateEntry | None:
        return self.store.get(symbol, timeframe)

    def get_snapshot(self, symbol: str, timeframe: str) -> MarketSnapshot:
        entry = self.store.get(symbol, timeframe)
        if entry and entry.snapshot:
            return normalize_snapshot(entry.snapshot)
        if self._worker and self.mode == DataMode.LIVE and self.use_ibkr:
            return normalize_snapshot(
                MarketSnapshot(
                    symbol=symbol,
                    timeframe=timeframe,
                    connected=self._fetcher.connected,
                    data_source="pending",
                )
            )
        snap = self._fetcher.fetch(symbol, timeframe)
        return normalize_snapshot(snap)

    def get_bundle(self, symbol: str, timeframe: str) -> AnalysisBundle | None:
        entry = self.store.get(symbol, timeframe)
        if entry and entry.bundle:
            return entry.bundle
        return None

    def get_simulation_status(self, symbol: str) -> SimulationStatus | None:
        return self._fetcher.get_simulation_status(symbol)

    def reset_simulation(self, symbol: str) -> SimulationStatus | None:
        status = self._fetcher.reset_simulation(symbol)
        if self._worker:
            self._worker.refresh_now()
        return status

    def reset_all_simulations(self, focus_symbol: str) -> None:
        symbols = self.watchlist_symbols(focus_symbol)
        self._fetcher.reset_all_simulations(symbols)
        if self._worker:
            self._worker.refresh_now()

    def tick_simulation(self, symbol: str, timeframe: str) -> MarketStateEntry | None:
        """Advance replay one step and refresh store (simulation playback)."""
        if self.mode != DataMode.SIMULATION:
            return None
        self._fetcher.set_simulation_playing(True)
        snap = normalize_snapshot(self._fetcher.fetch(symbol, timeframe))
        meta = self.registry.get(symbol)
        pipeline = self._worker.pipeline if self._worker else AnalysisPipeline()
        bundle = pipeline.run(snap, meta)
        return self.store.put(symbol, timeframe, snap, bundle, update_kind="analysis")

    def refresh_simulation(self, symbol: str, timeframe: str) -> MarketStateEntry | None:
        """Refresh snapshot without advancing cursor (paused / watchlist)."""
        if self.mode != DataMode.SIMULATION:
            return None
        self._fetcher.set_simulation_playing(False)
        snap = normalize_snapshot(self._fetcher.fetch(symbol, timeframe))
        meta = self.registry.get(symbol)
        pipeline = self._worker.pipeline if self._worker else AnalysisPipeline()
        bundle = pipeline.run(snap, meta)
        return self.store.put(symbol, timeframe, snap, bundle, update_kind="analysis")

    def get_watchlist_entries(self, timeframe: str, focus_symbol: str) -> list[WatchlistEntry]:
        now = datetime.now(timezone.utc)
        entries: list[WatchlistEntry] = []
        for sym in self.watchlist_symbols(focus_symbol):
            store_entry = self.store.get(sym, timeframe)
            sim_status = self.get_simulation_status(sym) if self.mode == DataMode.SIMULATION else None

            if store_entry and store_entry.bundle:
                d = store_entry.bundle.decision
                behaviour = getattr(store_entry.bundle.behaviour, "summary", "")
                rr = d.plan.rr_ratio
                updated = store_entry.updated_at
                stale = updated is None or (now - updated).total_seconds() > WATCHLIST_STALE_SEC
                data_source = store_entry.snapshot.data_source if store_entry.snapshot else ""
                entries.append(
                    WatchlistEntry(
                        symbol=sym,
                        decision=d.decision.value,
                        confidence=d.confidence,
                        long_score=d.long_score,
                        short_score=d.short_score,
                        behaviour=behaviour,
                        rr_ratio=rr,
                        updated_at=updated,
                        stale=stale,
                        simulation_progress=sim_status.progress_pct if sim_status else None,
                        data_source=data_source,
                    )
                )
            else:
                msg = sim_status.message if sim_status else "pending"
                entries.append(
                    WatchlistEntry(
                        symbol=sym,
                        decision="WAIT",
                        data_source=f"simulation ({msg})" if self.mode == DataMode.SIMULATION else "",
                        simulation_progress=sim_status.progress_pct if sim_status else None,
                        stale=True,
                    )
                )
        return entries

    @property
    def is_simulation(self) -> bool:
        return self.mode == DataMode.SIMULATION

    def set_simulation_playing(self, playing: bool) -> None:
        if self._worker:
            self._worker.set_simulation_playing(playing)
        else:
            self._fetcher.set_simulation_playing(playing)

    def set_simulation_speed(self, multiplier: int) -> None:
        self._fetcher.set_simulation_speed(multiplier)

    def fast_forward_simulation(self, symbol: str) -> None:
        self._fetcher.fast_forward_simulation(symbol)
        if self._worker:
            self._worker.refresh_now()
        else:
            self.refresh_simulation(symbol, "5m")

    def reset_instrument_state(self, symbol: str) -> None:
        sym = symbol.upper()
        self.store.clear_symbol(sym)
        self._fetcher._mock.reset_symbol(sym)
        if self.mode == DataMode.SIMULATION:
            self.reset_simulation(sym)

    def clear_timeframe_cache(self, symbol: str, timeframe: str) -> None:
        self.store.clear_entry(symbol, timeframe)

    def clear_session_cache(self, symbol: str) -> None:
        self.store.clear_symbol(symbol)

    def connection_status(self, symbol: str, snapshot=None) -> tuple[bool, bool]:
        from orderflowdash.models.data_mode import DataMode
        from orderflowdash.web.live_status import live_connection_status

        if self._worker and self.mode == DataMode.LIVE:
            health = self.store.health()
            snap = snapshot or MarketSnapshot(symbol=symbol, timeframe="5m", current_price=0.0)
            return live_connection_status(
                data_mode=self.mode,
                snapshot=snap,
                health=health,
                worker_enabled=True,
            )
        if snapshot is not None and (snapshot.data_source or "").lower() == "ibkr":
            if snapshot.bars or snapshot.current_price > 0:
                return True, True
        if self.mode == DataMode.SIMULATION:
            active = False
            if snapshot is not None:
                active = bool(snapshot.bars or snapshot.recent_ticks or snapshot.current_price > 0)
            elif self._fetcher.get_simulation_status(symbol):
                st = self._fetcher.get_simulation_status(symbol)
                active = st.total_ticks > 0 and st.connected if st else False
            return self._fetcher.connected, active
        if snapshot is not None:
            active = bool(snapshot.bars or snapshot.recent_ticks or snapshot.current_price > 0)
            return snapshot.connected, active
        return self._fetcher.connected, False

    def step_simulation(self, symbol: str, ticks: int | None = None) -> None:
        self._fetcher.step_simulation(symbol, ticks)
        if self._worker:
            self._worker.refresh_now()

    @property
    def last_update(self) -> datetime | None:
        return self._fetcher.last_update

    @property
    def connected(self) -> bool:
        if self.mode == DataMode.SIMULATION:
            return self._fetcher.connected
        return self._fetcher.connected

    @property
    def worker_health(self) -> WorkerHealth:
        return self.store.health()

    @property
    def worker_enabled(self) -> bool:
        return self._worker is not None

    def disconnect(self) -> None:
        if self._worker:
            self._worker.stop()
        elif self.use_ibkr or self.mode == DataMode.SIMULATION:
            self._fetcher.disconnect()

    def start_polling(
        self,
        symbol: str,
        timeframe: str,
        interval_sec: float,
        callback: Callable[[MarketSnapshot], None],
    ):
        import asyncio

        async def _poll() -> None:
            while True:
                callback(self.get_snapshot(symbol, timeframe))
                await asyncio.sleep(interval_sec)

        return asyncio.create_task(_poll())
