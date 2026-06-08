"""Dashboard session + DataService wiring for the web UI."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from orderflowdash.data.data_provider import DataService
from orderflowdash.data.market_state import MarketSnapshot, normalize_snapshot
from orderflowdash.data.market_state_store import WorkerHealth
from orderflowdash.models.data_mode import DataMode
from orderflowdash.models.instrument_metadata import InstrumentMetadata, InstrumentRegistry
from orderflowdash.engines.pipeline import AnalysisBundle, AnalysisPipeline
from orderflowdash.settings import AppSettings, load_settings
from orderflowdash.engines.acceptance_engine import AcceptanceEngine
from orderflowdash.ui.panels.acceptance import render_acceptance_panel
from orderflowdash.ui.panels.auction import render_auction_panel
from orderflowdash.ui.panels.chart import build_chart_payload
from orderflowdash.ui.panels.htf import render_htf_panel
from orderflowdash.ui.panels.behaviour import render_behaviour_panel
from orderflowdash.ui.panels.reversal_probability import render_reversal_panel
from orderflowdash.ui.panels.decision_panel import render_decision_panel
from orderflowdash.ui.panels.scores import render_scores_panel
from orderflowdash.ui.panels.trade_quality import render_trade_quality_panel
from orderflowdash.ui.panels.risk_reward import render_rr_panel
from orderflowdash.ui.panels.liquidity import render_liquidity_panel
from orderflowdash.ui.panels.orderflow_control import render_orderflow_panel
from orderflowdash.ui.panels.market_internals import render_market_internals_panel
from orderflowdash.engines.market_internals_engine import MarketInternalsEngine
from orderflowdash.ui.panels.alertes import render_alertes_panel
from orderflowdash.engines.alert_log_engine import AlertLogEngine
from orderflowdash.ui.panels.day_type_state import render_day_type_panel
from orderflowdash.engines.day_type_engine import DayTypeEngine
from orderflowdash.ui.panels.inventory_state import render_inventory_panel
from orderflowdash.engines.inventory_engine import InventoryEngine
from orderflowdash.engines.volatility_engine import VolatilityEngine
from orderflowdash.ui.panels.volatility_state import render_volatility_panel
from orderflowdash.web.live_feed import LiveFeedPublisher
from orderflowdash.web.live_status import live_connection_status
from orderflowdash.web.ws_feed import WSBroadcaster
from orderflowdash.web.panels import (
    SESSIONS,
    SIM_SPEEDS,
    TIMEFRAME_OPTIONS,
    header_instruments,
    is_valid_timeframe,
)
from orderflowdash.web.header_status import (
    format_market_time,
    format_uptime,
    resolve_connection_status,
    resolve_worker_status,
)
from orderflowdash.web.timeframes import display_timeframe, normalize_timeframe


def _service_key(mode: DataMode, settings: AppSettings) -> str:
    if mode == DataMode.SIMULATION:
        return f"{mode.value}_{settings.postgres.dsn}"
    return f"{mode.value}_{settings.ibkr.host}_{settings.ibkr.port}"


@dataclass
class DashboardSession:
    symbol: str = "ES"
    timeframe: str = "5m"
    session: str = "NY Open"
    data_mode: DataMode = DataMode.LIVE
    sim_playing: bool = False
    sim_speed: int = 1
    app_start_time: float = field(default_factory=time.time)


class DashboardContext:
    """Thread-safe dashboard state and backend access."""

    def __init__(
        self,
        settings: AppSettings | None = None,
        *,
        data_mode: DataMode | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.registry = InstrumentRegistry.from_yaml()
        self.session = DashboardSession()
        if data_mode is not None:
            self.session.data_mode = data_mode
        self._lock = threading.RLock()
        self._service_key: str | None = None
        self._data_service: DataService | None = None
        self._service_init_pending = False
        self._init_thread: threading.Thread | None = None
        self._volatility_engine = VolatilityEngine()
        self._inventory_engine = InventoryEngine()
        self._day_type_engine = DayTypeEngine()
        self._alert_log_engine = AlertLogEngine()
        self._market_internals_engine = MarketInternalsEngine()
        self._acceptance_engine = AcceptanceEngine()
        self._last_fetch_at: datetime | None = None
        self.broadcaster = WSBroadcaster()
        self._live_feed = LiveFeedPublisher(self, self.broadcaster)
        self._bundle_memo_key: tuple[str, str, int] | None = None
        self._bundle_memo: AnalysisBundle | None = None
        self._bootstrap_data_service()

    def _attach_store_listener(self, service: DataService | None) -> None:
        if service is None:
            return
        service.store.set_listener(self._live_feed.on_store_update)

    def _bootstrap_data_service(self) -> None:
        """Start the default data mode when the server comes up."""
        if self.session.data_mode != DataMode.LIVE:
            return
        live_ibkr = self.settings.ibkr.enabled
        with self._lock:
            if self._data_service is not None or self._service_init_pending:
                return
            if live_ibkr:
                self._service_init_pending = True
                self._schedule_service_init()

    def _disconnect_service_sync(self, service: DataService | None) -> None:
        if service is None:
            return
        try:
            service.disconnect()
        except Exception:
            pass

    def _wait_for_service(self, key: str, timeout_sec: float = 15.0) -> DataService | None:
        deadline = time.time() + timeout_sec
        while time.time() < deadline:
            with self._lock:
                if self._data_service is not None and self._service_key == key:
                    return self._data_service
                pending = self._service_init_pending
            if not pending:
                break
            time.sleep(0.05)
        with self._lock:
            if self._data_service is not None and self._service_key == key:
                self._attach_store_listener(self._data_service)
                return self._data_service
        return None

    def _schedule_service_init(self) -> None:
        with self._lock:
            if not self._service_init_pending:
                return
            if self._init_thread is not None and self._init_thread.is_alive():
                return

            def _init() -> None:
                svc: DataService | None = None
                replace_old: DataService | None = None
                try:
                    with self._lock:
                        if not self._service_init_pending:
                            return
                        mode = self.session.data_mode
                        use_ibkr = self.settings.ibkr.enabled
                        settings = self.settings
                        symbol = self.session.symbol
                        timeframe = self.session.timeframe
                        sim_playing = self.session.sim_playing
                        sim_speed = self.session.sim_speed
                        expected_key = _service_key(mode, settings)

                    if use_ibkr:
                        from orderflowdash.data.ibkr_client import _ensure_event_loop

                        _ensure_event_loop()

                    svc = DataService(mode=mode, use_ibkr=use_ibkr, settings=settings)
                    svc.initialize()
                    svc.set_simulation_speed(sim_speed)
                    svc.update_subscription(symbol, timeframe)
                    svc.set_simulation_playing(sim_playing)
                    if svc.is_simulation and not sim_playing:
                        entry = svc.get_entry(symbol, timeframe)
                        if not entry or not entry.snapshot:
                            svc.refresh_simulation(symbol, timeframe)

                    with self._lock:
                        if (
                            self._service_init_pending
                            and _service_key(self.session.data_mode, self.settings) == expected_key
                        ):
                            replace_old = self._data_service
                            self._data_service = svc
                            self._service_key = expected_key
                            self._attach_store_listener(svc)
                            svc = None
                finally:
                    if svc is not None:
                        svc.disconnect()
                    if replace_old is not None:
                        self._disconnect_service_sync(replace_old)
                    with self._lock:
                        self._service_init_pending = False

            self._init_thread = threading.Thread(
                target=_init, daemon=True, name="ofdash-service-init"
            )
            self._init_thread.start()

    def _ensure_service(self) -> DataService:
        mode = self.session.data_mode
        key = _service_key(mode, self.settings)
        live_ibkr = mode == DataMode.LIVE and self.settings.ibkr.enabled

        svc = self._wait_for_service(key, timeout_sec=5.0 if live_ibkr else 3.0)
        if svc is not None:
            self._attach_store_listener(svc)
            return svc

        to_disconnect: DataService | None = None
        schedule_init = False

        with self._lock:
            if self._data_service is not None and self._service_key == key:
                self._attach_store_listener(self._data_service)
                return self._data_service
            if self._service_init_pending:
                schedule_init = False
            elif live_ibkr:
                schedule_init = True
                self._service_init_pending = True
                self._schedule_service_init()
            else:
                to_disconnect = self._data_service
                self._data_service = None
                self._service_key = None

        if to_disconnect is not None:
            self._disconnect_service_sync(to_disconnect)

        if live_ibkr and (schedule_init or self._service_init_pending):
            svc = self._wait_for_service(key, timeout_sec=2.0)
            if svc is not None:
                self._attach_store_listener(svc)
                return svc
            with self._lock:
                if self._data_service is not None and self._service_key == key:
                    return self._data_service
            raise RuntimeError("IBKR data service still initializing")

        with self._lock:
            if self._data_service is not None and self._service_key == key:
                self._attach_store_listener(self._data_service)
                return self._data_service
            if live_ibkr:
                raise RuntimeError("IBKR data service unavailable")
            to_disconnect = self._data_service
            svc = DataService(
                mode=mode,
                use_ibkr=False,
                settings=self.settings,
            )
            self._data_service = svc
            self._service_key = key

        svc.initialize()
        svc.update_subscription(self.session.symbol, self.session.timeframe)
        if mode == DataMode.SIMULATION:
            svc.reset_simulation(self.session.symbol)

        self._attach_store_listener(svc)

        if to_disconnect is not None and to_disconnect is not svc:
            self._disconnect_service_sync(to_disconnect)
        return svc

    def apply_control(self, payload: dict) -> None:
        to_disconnect: DataService | None = None
        schedule_init = False
        deferred_stop = False
        deferred_ff = False

        with self._lock:
            action = payload.get("action", "")
            prev_symbol = self.session.symbol
            prev_timeframe = self.session.timeframe
            prev_session = self.session.session

            if "symbol" in payload and payload["symbol"]:
                sym = str(payload["symbol"]).upper()
                if sym in self.registry.symbols():
                    self.session.symbol = sym
            if "timeframe" in payload and payload["timeframe"]:
                tf = normalize_timeframe(str(payload["timeframe"]))
                if is_valid_timeframe(tf):
                    self.session.timeframe = tf
            if "session" in payload and payload["session"] in SESSIONS:
                self.session.session = str(payload["session"])
            if "sim_speed" in payload:
                try:
                    speed = int(payload["sim_speed"])
                except (TypeError, ValueError):
                    speed = self.session.sim_speed
                if speed in SIM_SPEEDS:
                    self.session.sim_speed = speed

            mode_switch = action in ("set_live", "set_simulation")

            if action == "set_simulation":
                self.session.data_mode = DataMode.SIMULATION
                self.session.sim_playing = False
                self._service_key = None
                self._alert_log_engine.reset()
            elif action == "set_live":
                self.session.data_mode = DataMode.LIVE
                self.session.sim_playing = False
                self._service_key = None
                self._alert_log_engine.reset()
            elif action == "play":
                self.session.sim_playing = True
            elif action == "pause":
                self.session.sim_playing = False
            elif action == "stop":
                self.session.sim_playing = False
                deferred_stop = True
            elif action == "fast_forward":
                deferred_ff = True

            if mode_switch:
                to_disconnect = self._data_service
                self._data_service = None
                self._service_key = None
                self._last_fetch_at = None
                self._service_init_pending = True
                schedule_init = True

        if to_disconnect is not None:
            self._disconnect_service_sync(to_disconnect)
        if schedule_init:
            self._schedule_service_init()
            return

        if deferred_stop:
            svc = self._ensure_service()
            if svc.is_simulation:
                svc.reset_simulation(self.session.symbol)
                self._alert_log_engine.reset(self.session.symbol)
            return
        if deferred_ff:
            svc = self._ensure_service()
            if svc.is_simulation:
                svc.fast_forward_simulation(self.session.symbol)
            return

        svc = self._ensure_service()
        svc.set_simulation_speed(self.session.sim_speed)

        symbol_changed = self.session.symbol != prev_symbol
        timeframe_changed = self.session.timeframe != prev_timeframe
        session_changed = self.session.session != prev_session

        if symbol_changed:
            svc.reset_instrument_state(self.session.symbol)
            self._alert_log_engine.reset()
        elif timeframe_changed:
            svc.clear_timeframe_cache(self.session.symbol, self.session.timeframe)
        elif session_changed:
            svc.clear_session_cache(self.session.symbol)

        svc.update_subscription(self.session.symbol, self.session.timeframe)
        svc.set_simulation_playing(self.session.sim_playing)

        if svc.is_simulation:
            if self.session.sim_playing:
                svc.tick_simulation(self.session.symbol, self.session.timeframe)
            else:
                entry = svc.get_entry(self.session.symbol, self.session.timeframe)
                if not entry or not entry.snapshot:
                    svc.refresh_simulation(self.session.symbol, self.session.timeframe)

    def _get_snapshot_unlocked(self) -> MarketSnapshot:
        sym = self.session.symbol
        tf = self.session.timeframe
        with self._lock:
            pending = self._service_init_pending
            svc = self._data_service
            is_sim = self.session.data_mode == DataMode.SIMULATION
            sim_playing = self.session.sim_playing

        if svc is None and pending:
            return MarketSnapshot(
                symbol=sym,
                timeframe=tf,
                current_price=0.0,
                data_source="pending",
            )

        if not is_sim and svc is not None and svc.worker_enabled and svc.use_ibkr:
            entry = svc.get_entry(sym, tf)
            if entry and entry.snapshot:
                snap = normalize_snapshot(entry.snapshot)
                self._last_fetch_at = entry.updated_at
                return snap
            return MarketSnapshot(
                symbol=sym,
                timeframe=tf,
                current_price=0.0,
                data_source="pending",
            )

        if svc is None:
            svc = self._ensure_service()

        if is_sim:
            if self.session.sim_playing:
                entry = svc.tick_simulation(sym, tf)
                if entry and entry.snapshot:
                    self._last_fetch_at = datetime.now(timezone.utc)
                    return normalize_snapshot(entry.snapshot)
            entry = svc.get_entry(sym, tf)
            if entry and entry.snapshot:
                self._last_fetch_at = datetime.now(timezone.utc)
                return normalize_snapshot(entry.snapshot)
            entry = svc.refresh_simulation(sym, tf)
            if entry and entry.snapshot:
                self._last_fetch_at = datetime.now(timezone.utc)
                return normalize_snapshot(entry.snapshot)

        entry = svc.get_entry(sym, tf)
        if entry and entry.snapshot:
            snap = normalize_snapshot(entry.snapshot)
            self._last_fetch_at = entry.updated_at
            return snap

        if svc.worker_enabled and svc.use_ibkr:
            return MarketSnapshot(
                symbol=sym,
                timeframe=tf,
                current_price=0.0,
                connected=False,
                data_source="pending",
            )

        snap = normalize_snapshot(svc.get_snapshot(sym, tf))
        self._last_fetch_at = datetime.now(timezone.utc)
        return snap

    def get_snapshot(self) -> MarketSnapshot:
        with self._lock:
            return self._get_snapshot_unlocked()

    def _get_bundle_unlocked(self, snap: MarketSnapshot | None = None) -> AnalysisBundle:
        sym = self.session.symbol
        tf = self.session.timeframe
        svc = self._data_service
        if svc is None:
            svc = self._ensure_service()
        if snap is None:
            snap = self._get_snapshot_unlocked()
        meta = self.registry.get(sym)
        store_version = int(svc.store.version)
        memo_key = (sym, tf, store_version)
        if self._bundle_memo_key == memo_key and self._bundle_memo is not None:
            return self._bundle_memo

        bundle = svc.get_bundle(sym, tf)
        if bundle is not None:
            self._bundle_memo_key = memo_key
            self._bundle_memo = bundle
            return bundle

        if svc.worker_enabled and svc.use_ibkr:
            bundle = AnalysisPipeline().run(snap, meta)
            self._bundle_memo_key = memo_key
            self._bundle_memo = bundle
            return bundle

        if not svc.is_simulation and svc.worker_enabled:
            bundle = AnalysisPipeline().run(snap, meta)
            self._bundle_memo_key = memo_key
            self._bundle_memo = bundle
            return bundle

        bundle = AnalysisPipeline().run(snap, meta)
        svc.store.put(sym, tf, snap, bundle)
        self._bundle_memo_key = memo_key
        self._bundle_memo = bundle
        return bundle

    def _read_live_store(self) -> tuple[DataService | None, MarketSnapshot, AnalysisBundle | None, WorkerHealth | None]:
        """Read worker store only — safe on HTTP thread, no IBKR calls."""
        with self._lock:
            sym = self.session.symbol
            tf = self.session.timeframe
            svc = self._data_service
            pending = self._service_init_pending
        if svc is None:
            snap = MarketSnapshot(
                symbol=sym,
                timeframe=tf,
                current_price=0.0,
                data_source="pending" if pending else "mock",
            )
            return None, snap, None, None
        entry = svc.get_entry(sym, tf)
        health = svc.worker_health
        if entry and entry.snapshot:
            return svc, normalize_snapshot(entry.snapshot), entry.bundle, health
        snap = MarketSnapshot(
            symbol=sym,
            timeframe=tf,
            current_price=0.0,
            data_source="pending",
        )
        return svc, snap, None, health

    def build_critical_partials(self) -> dict:
        """Render hot-path panels from worker store (no global lock, no IBKR)."""
        svc, snap, bundle, _health = self._read_live_store()
        if bundle is None or svc is None:
            return {}
        with self._lock:
            meta = self.registry.get(self.session.symbol)
        acceptance = self._acceptance_engine.analyze(snap, meta)
        return {
            "auction": render_auction_panel(bundle.auction, snap, meta),
            "orderflow": render_orderflow_panel(bundle.orderflow, snap),
            "htf": render_htf_panel(bundle.structure),
            "acceptance": render_acceptance_panel(acceptance),
            "scores": render_scores_panel(bundle.decision),
            "decision": render_decision_panel(bundle, snap, meta),
        }

    def build_deferred_partials(self) -> dict:
        svc, snap, bundle, _health = self._read_live_store()
        if bundle is None or svc is None:
            return {}
        with self._lock:
            meta = self.registry.get(self.session.symbol)
            tf = self.session.timeframe
            data_mode = self.session.data_mode
        return {
            "intel-mkt": render_market_internals_panel(
                self._market_internals_engine.analyze(snap, bundle, meta, data_mode=data_mode)
            ),
            "intel-vol": render_volatility_panel(
                self._volatility_engine.analyze(snap, meta, timeframe=tf)
            ),
            "intel-inv": render_inventory_panel(self._inventory_engine.analyze(snap, meta)),
            "intel-day": render_day_type_panel(
                self._day_type_engine.analyze(snap, bundle.structure, meta)
            ),
            "intel-news": render_alertes_panel(
                self._alert_log_engine.analyze(snap, bundle, meta, data_mode=data_mode)
            ),
            "behaviour": render_behaviour_panel(bundle.behaviour, snap),
            "liquidity": render_liquidity_panel(bundle.liquidity, snap),
            "rr": render_rr_panel(bundle.rr_long, bundle.rr_short),
            "trade-quality": render_trade_quality_panel(bundle),
            "alerts": render_reversal_panel(bundle.reversal),
        }

    def build_market_internals_html(self) -> str:
        with self._lock:
            snap = self._get_snapshot_unlocked()
            bundle = self._get_bundle_unlocked(snap)
            meta = self.registry.get(self.session.symbol)
            result = self._market_internals_engine.analyze(
                snap,
                bundle,
                meta,
                data_mode=self.session.data_mode,
            )
            return render_market_internals_panel(result)

    def build_volatility_html(self) -> str:
        with self._lock:
            snap = self._get_snapshot_unlocked()
            meta = self.registry.get(self.session.symbol)
            result = self._volatility_engine.analyze(
                snap, meta, timeframe=self.session.timeframe
            )
            return render_volatility_panel(result)

    def build_inventory_html(self) -> str:
        with self._lock:
            snap = self._get_snapshot_unlocked()
            meta = self.registry.get(self.session.symbol)
            result = self._inventory_engine.analyze(snap, meta)
            return render_inventory_panel(result)

    def build_day_type_html(self) -> str:
        with self._lock:
            snap = self._get_snapshot_unlocked()
            bundle = self._get_bundle_unlocked(snap)
            meta = self.registry.get(self.session.symbol)
            result = self._day_type_engine.analyze(snap, bundle.structure, meta)
            return render_day_type_panel(result)

    def build_alertes_html(self) -> str:
        with self._lock:
            snap = self._get_snapshot_unlocked()
            bundle = self._get_bundle_unlocked(snap)
            meta = self.registry.get(self.session.symbol)
            entries = self._alert_log_engine.analyze(
                snap, bundle, meta, data_mode=self.session.data_mode
            )
            return render_alertes_panel(entries)

    def build_auction_html(self) -> str:
        with self._lock:
            snap = self._get_snapshot_unlocked()
            bundle = self._get_bundle_unlocked(snap)
            meta = self.registry.get(self.session.symbol)
            return render_auction_panel(bundle.auction, snap, meta)

    def build_htf_html(self) -> str:
        with self._lock:
            snap = self._get_snapshot_unlocked()
            bundle = self._get_bundle_unlocked(snap)
            return render_htf_panel(bundle.structure)

    def build_acceptance_html(self) -> str:
        with self._lock:
            snap = self._get_snapshot_unlocked()
            meta = self.registry.get(self.session.symbol)
            result = self._acceptance_engine.analyze(snap, meta)
            return render_acceptance_panel(result)

    def build_orderflow_html(self) -> str:
        with self._lock:
            snap = self._get_snapshot_unlocked()
            bundle = self._get_bundle_unlocked(snap)
            return render_orderflow_panel(bundle.orderflow, snap)

    def build_behaviour_html(self) -> str:
        with self._lock:
            snap = self._get_snapshot_unlocked()
            bundle = self._get_bundle_unlocked(snap)
            return render_behaviour_panel(bundle.behaviour, snap)

    def build_liquidity_html(self) -> str:
        with self._lock:
            snap = self._get_snapshot_unlocked()
            bundle = self._get_bundle_unlocked(snap)
            return render_liquidity_panel(bundle.liquidity, snap)

    def build_rr_html(self) -> str:
        with self._lock:
            snap = self._get_snapshot_unlocked()
            bundle = self._get_bundle_unlocked(snap)
            return render_rr_panel(bundle.rr_long, bundle.rr_short)

    def build_trade_quality_html(self) -> str:
        with self._lock:
            snap = self._get_snapshot_unlocked()
            bundle = self._get_bundle_unlocked(snap)
            return render_trade_quality_panel(bundle)

    def build_scores_html(self) -> str:
        with self._lock:
            snap = self._get_snapshot_unlocked()
            bundle = self._get_bundle_unlocked(snap)
            return render_scores_panel(bundle.decision)

    def build_decision_html(self) -> str:
        with self._lock:
            snap = self._get_snapshot_unlocked()
            bundle = self._get_bundle_unlocked(snap)
            meta = self.registry.get(self.session.symbol)
            return render_decision_panel(bundle, snap, meta)

    def build_reversal_html(self) -> str:
        with self._lock:
            snap = self._get_snapshot_unlocked()
            bundle = self._get_bundle_unlocked(snap)
            return render_reversal_panel(bundle.reversal)

    def build_page_ssr(self) -> dict:
        """Single-pass SSR payload for the dashboard page (runs off the event loop)."""
        state = self.build_state(quick=True)
        return {
            "state": state,
            "chart_payload": self.build_chart_payload(),
            "auction_html": self.build_auction_html(),
            "htf_html": self.build_htf_html(),
            "acceptance_html": self.build_acceptance_html(),
            "orderflow_html": self.build_orderflow_html(),
            "behaviour_html": self.build_behaviour_html(),
            "liquidity_html": self.build_liquidity_html(),
            "rr_html": self.build_rr_html(),
            "trade_quality_html": self.build_trade_quality_html(),
            "scores_html": self.build_scores_html(),
            "decision_html": self.build_decision_html(),
            "reversal_html": self.build_reversal_html(),
            "volatility_html": self.build_volatility_html(),
            "inventory_html": self.build_inventory_html(),
            "day_type_html": self.build_day_type_html(),
            "alertes_html": self.build_alertes_html(),
            "market_internals_html": self.build_market_internals_html(),
        }

    def build_chart_payload(self, *, embed_height: int = 200) -> dict:
        with self._lock:
            snap = self._get_snapshot_unlocked()
            meta = self.registry.get(self.session.symbol)
            return build_chart_payload(
                snap,
                meta,
                self.session.timeframe,
                session=self.session.session,
                data_mode=self.session.data_mode.value,
                embed_height=embed_height,
            )

    def _connecting_state(self, sym: str, tf: str, meta: InstrumentMetadata, is_sim: bool) -> dict:
        uptime_sec = int(time.time() - self.session.app_start_time)
        return {
            "symbol": sym,
            "timeframe": tf,
            "timeframe_display": display_timeframe(tf),
            "session": self.session.session,
            "data_mode": self.session.data_mode.value,
            "sim_playing": self.session.sim_playing,
            "sim_speed": self.session.sim_speed,
            "sim_progress": None,
            "sim_ticks": None,
            "sim_message": "Connecting…",
            "connected": False,
            "connection_label": "CONNECTING",
            "connection_css": "no-data",
            "data_label": "SIMULATION" if is_sim else "LIVE",
            "data_css": "sim" if is_sim else "live",
            "worker_label": "LAGGING",
            "worker_css": "lagging",
            "worker_ok": False,
            "uptime": format_uptime(uptime_sec),
            "market_time": "--:--:--",
            "time_et": "--:--:--",
            "data_delay_ms": 0,
            "is_simulation": is_sim,
            "symbols": header_instruments(self.registry.symbols()),
            "timeframes": list(TIMEFRAME_OPTIONS),
            "sim_speeds": list(SIM_SPEEDS),
            "sessions": list(SESSIONS),
            "meta": _meta_dict(meta),
            "store_version": 0,
            "current_price": 0.0,
            "bid": None,
            "ask": None,
            "delta": 0.0,
            "cumulative_delta": 0.0,
            "buy_volume": 0.0,
            "sell_volume": 0.0,
            "ohlc": "",
            "ohlc_class": "neutral",
        }

    def build_state(self, *, quick: bool = False) -> dict:
        with self._lock:
            sym = self.session.symbol
            tf = self.session.timeframe
            meta = self.registry.get(sym)
            is_sim = self.session.data_mode == DataMode.SIMULATION
            pending = self._service_init_pending

        if quick:
            svc, snap, _bundle, health = self._read_live_store()
            if svc is None:
                return self._connecting_state(sym, tf, meta, is_sim)
            entry = svc.get_entry(sym, tf)
            health = health or svc.worker_health
            ibkr_connected, market_data_active = live_connection_status(
                data_mode=self.session.data_mode,
                snapshot=snap,
                health=health,
                worker_enabled=svc.worker_enabled,
            )
            connection_label, connection_css = resolve_connection_status(
                data_mode=self.session.data_mode,
                ibkr_connected=ibkr_connected,
                market_data_active=market_data_active,
            )
            worker_label, worker_css = resolve_worker_status(
                worker_enabled=svc.worker_enabled,
                health=health,
                entry=entry,
                last_fetch_at=entry.updated_at if entry else None,
            )
            uptime_sec = int(time.time() - self.session.app_start_time)
            market_time = format_market_time(snap, meta, data_mode=self.session.data_mode)
            data_delay_ms = 0
            if not is_sim and snap.timestamp:
                ts = snap.timestamp
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                data_delay_ms = max(
                    0, int((datetime.now(timezone.utc) - ts).total_seconds() * 1000)
                )
            from orderflowdash.ui.panels.chart import _ohlc_line

            ohlc, ohlc_cls = _ohlc_line(snap.bars, snap.current_price)
            return {
                "symbol": sym,
                "timeframe": tf,
                "timeframe_display": display_timeframe(tf),
                "session": self.session.session,
                "data_mode": self.session.data_mode.value,
                "sim_playing": self.session.sim_playing,
                "sim_speed": self.session.sim_speed,
                "sim_progress": None,
                "sim_ticks": None,
                "sim_message": "",
                "connected": ibkr_connected and market_data_active,
                "connection_label": connection_label,
                "connection_css": connection_css,
                "data_label": "SIMULATION" if is_sim else "LIVE",
                "data_css": "sim" if is_sim else "live",
                "worker_label": worker_label,
                "worker_css": worker_css,
                "worker_ok": worker_label == "OK",
                "uptime": format_uptime(uptime_sec),
                "market_time": market_time,
                "time_et": market_time,
                "data_delay_ms": data_delay_ms,
                "is_simulation": is_sim,
                "symbols": header_instruments(self.registry.symbols()),
                "timeframes": list(TIMEFRAME_OPTIONS),
                "sim_speeds": list(SIM_SPEEDS),
                "sessions": list(SESSIONS),
                "meta": _meta_dict(meta),
                "store_version": int(svc.store.version),
                "current_price": snap.current_price,
                "bid": snap.bid,
                "ask": snap.ask,
                "delta": snap.delta,
                "cumulative_delta": snap.cumulative_delta,
                "buy_volume": snap.buy_volume,
                "sell_volume": snap.sell_volume,
                "ohlc": ohlc,
                "ohlc_class": ohlc_cls,
            }

        with self._lock:
            uptime_sec = int(time.time() - self.session.app_start_time)
            svc = self._data_service
            if svc is None and pending:
                return self._connecting_state(sym, tf, meta, is_sim)

        if svc is None:
            try:
                svc = self._ensure_service()
            except RuntimeError:
                return self._connecting_state(sym, tf, meta, is_sim)

        snap = self._get_snapshot_unlocked()
        entry = svc.get_entry(sym, tf)
        health = svc.worker_health
        ibkr_connected, market_data_active = live_connection_status(
            data_mode=self.session.data_mode,
            snapshot=snap,
            health=health,
            worker_enabled=svc.worker_enabled,
        )
        connection_label, connection_css = resolve_connection_status(
            data_mode=self.session.data_mode,
            ibkr_connected=ibkr_connected,
            market_data_active=market_data_active,
        )
        worker_label, worker_css = resolve_worker_status(
            worker_enabled=svc.worker_enabled,
            health=health,
            entry=entry,
            last_fetch_at=self._last_fetch_at,
        )

        uptime_sec = int(time.time() - self.session.app_start_time)
        is_sim = self.session.data_mode == DataMode.SIMULATION
        market_time = format_market_time(snap, meta, data_mode=self.session.data_mode)

        data_delay_ms = 0
        if not is_sim and snap.timestamp:
            ts = snap.timestamp
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            data_delay_ms = max(0, int((datetime.now(timezone.utc) - ts).total_seconds() * 1000))

        sim_progress: float | None = None
        sim_ticks: str | None = None
        sim_message = ""
        if is_sim:
            sim_st = svc.get_simulation_status(sym)
            if sim_st:
                sim_progress = sim_st.progress_pct
                sim_ticks = f"{sim_st.cursor}/{sim_st.total_ticks}"
                sim_message = sim_st.message

        from orderflowdash.ui.panels.chart import _ohlc_line

        ohlc, ohlc_cls = _ohlc_line(snap.bars, snap.current_price)

        return {
            "symbol": sym,
            "timeframe": tf,
            "timeframe_display": display_timeframe(tf),
            "session": self.session.session,
            "data_mode": self.session.data_mode.value,
            "sim_playing": self.session.sim_playing,
            "sim_speed": self.session.sim_speed,
            "sim_progress": sim_progress,
            "sim_ticks": sim_ticks,
            "sim_message": sim_message,
            "connected": ibkr_connected and market_data_active,
            "connection_label": connection_label,
            "connection_css": connection_css,
            "data_label": "SIMULATION" if is_sim else "LIVE",
            "data_css": "sim" if is_sim else "live",
            "worker_label": worker_label,
            "worker_css": worker_css,
            "worker_ok": worker_label == "OK",
            "uptime": format_uptime(uptime_sec),
            "market_time": market_time,
            "time_et": market_time,
            "data_delay_ms": data_delay_ms,
            "is_simulation": is_sim,
            "symbols": header_instruments(self.registry.symbols()),
            "timeframes": list(TIMEFRAME_OPTIONS),
            "sim_speeds": list(SIM_SPEEDS),
            "sessions": list(SESSIONS),
            "meta": _meta_dict(meta),
            "store_version": int(svc.store.version),
            "current_price": snap.current_price,
            "bid": snap.bid,
            "ask": snap.ask,
            "delta": snap.delta,
            "cumulative_delta": snap.cumulative_delta,
            "buy_volume": snap.buy_volume,
            "sell_volume": snap.sell_volume,
            "ohlc": ohlc,
            "ohlc_class": ohlc_cls,
        }

    def build_quote_ws_message(self) -> dict:
        """Lightweight tick/quote frame pushed on every store update."""
        state = self.build_state(quick=True)
        return {
            "type": "quote",
            "store_version": state.get("store_version", 0),
            "current_price": state.get("current_price", 0.0),
            "bid": state.get("bid"),
            "ask": state.get("ask"),
            "delta": state.get("delta", 0.0),
            "cumulative_delta": state.get("cumulative_delta", 0.0),
            "buy_volume": state.get("buy_volume", 0.0),
            "sell_volume": state.get("sell_volume", 0.0),
            "ohlc": state.get("ohlc", ""),
            "ohlc_class": state.get("ohlc_class", "neutral"),
            "connection_label": state.get("connection_label", ""),
            "connection_css": state.get("connection_css", ""),
            "worker_label": state.get("worker_label", ""),
            "worker_css": state.get("worker_css", ""),
            "worker_ok": state.get("worker_ok", False),
            "connected": state.get("connected", False),
            "market_time": state.get("market_time", ""),
            "data_delay_ms": state.get("data_delay_ms", 0),
        }


def _meta_dict(meta: InstrumentMetadata) -> dict:
    return {
        "symbol": meta.symbol,
        "description": meta.description,
        "tick_size": meta.tick_size,
        "point_value": meta.point_value,
        "multiplier": meta.multiplier,
        "exchange": meta.exchange,
        "currency": meta.currency,
    }
