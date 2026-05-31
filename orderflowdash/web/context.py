"""Dashboard session + DataService wiring for the web UI."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from orderflowdash.data.data_provider import DataService
from orderflowdash.data.market_state import MarketSnapshot, normalize_snapshot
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
from orderflowdash.web.panels import SESSIONS, TIMEFRAMES


def _service_key(mode: DataMode, settings: AppSettings) -> str:
    if mode == DataMode.SIMULATION:
        return f"{mode.value}_{settings.postgres.dsn}"
    return f"{mode.value}_{settings.ibkr.host}_{settings.ibkr.port}"


@dataclass
class DashboardSession:
    symbol: str = "ES"
    timeframe: str = "5m"
    session: str = "NY OPEN"
    data_mode: DataMode = DataMode.SIMULATION
    sim_playing: bool = False
    app_start_time: float = field(default_factory=time.time)


class DashboardContext:
    """Thread-safe dashboard state and backend access."""

    def __init__(self, settings: AppSettings | None = None) -> None:
        self.settings = settings or load_settings()
        self.registry = InstrumentRegistry.from_yaml()
        self.session = DashboardSession()
        self._lock = threading.Lock()
        self._service_key: str | None = None
        self._data_service: DataService | None = None
        self._volatility_engine = VolatilityEngine()
        self._inventory_engine = InventoryEngine()
        self._day_type_engine = DayTypeEngine()
        self._alert_log_engine = AlertLogEngine()
        self._market_internals_engine = MarketInternalsEngine()
        self._acceptance_engine = AcceptanceEngine()

    def _ensure_service(self) -> DataService:
        mode = self.session.data_mode
        key = _service_key(mode, self.settings)
        if self._data_service is None or self._service_key != key:
            if self._data_service is not None:
                self._data_service.disconnect()
            self._data_service = DataService(
                mode=mode,
                use_ibkr=False,
                settings=self.settings,
            )
            self._data_service.initialize()
            self._service_key = key
            self._data_service.update_subscription(self.session.symbol, self.session.timeframe)
            if mode == DataMode.SIMULATION:
                self._data_service.reset_simulation(self.session.symbol)
        return self._data_service

    def apply_control(self, payload: dict) -> None:
        with self._lock:
            action = payload.get("action", "")
            if "symbol" in payload and payload["symbol"]:
                sym = str(payload["symbol"]).upper()
                if sym in self.registry.symbols():
                    self.session.symbol = sym
            if "timeframe" in payload and payload["timeframe"] in TIMEFRAMES:
                self.session.timeframe = str(payload["timeframe"])
            if "session" in payload and payload["session"] in SESSIONS:
                self.session.session = str(payload["session"])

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
                svc = self._ensure_service()
                if svc.is_simulation:
                    svc.reset_simulation(self.session.symbol)
                    self._alert_log_engine.reset(self.session.symbol)

            svc = self._ensure_service()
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
        svc = self._ensure_service()
        sym = self.session.symbol
        tf = self.session.timeframe

        if svc.is_simulation:
            if self.session.sim_playing:
                entry = svc.tick_simulation(sym, tf)
                if entry and entry.snapshot:
                    return normalize_snapshot(entry.snapshot)
            entry = svc.get_entry(sym, tf)
            if entry and entry.snapshot:
                return normalize_snapshot(entry.snapshot)
            entry = svc.refresh_simulation(sym, tf)
            if entry and entry.snapshot:
                return normalize_snapshot(entry.snapshot)

        entry = svc.get_entry(sym, tf)
        if entry and entry.snapshot:
            return normalize_snapshot(entry.snapshot)
        return normalize_snapshot(svc.get_snapshot(sym, tf))

    def get_snapshot(self) -> MarketSnapshot:
        with self._lock:
            return self._get_snapshot_unlocked()

    def _get_bundle_unlocked(self, snap: MarketSnapshot | None = None) -> AnalysisBundle:
        svc = self._ensure_service()
        sym = self.session.symbol
        tf = self.session.timeframe
        if snap is None:
            snap = self._get_snapshot_unlocked()
        meta = self.registry.get(sym)
        bundle = svc.get_bundle(sym, tf)
        if bundle is not None:
            return bundle
        bundle = AnalysisPipeline().run(snap, meta)
        svc.store.put(sym, tf, snap, bundle)
        return bundle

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

    def build_state(self) -> dict:
        with self._lock:
            svc = self._ensure_service()
            meta = self.registry.get(self.session.symbol)
            health = svc.worker_health
            worker_ok: bool | None = None
            if svc.worker_enabled:
                worker_ok = health.running and health.last_error is None

            uptime_sec = int(time.time() - self.session.app_start_time)
            h, rem = divmod(uptime_sec, 3600)
            m, s = divmod(rem, 60)
            now_et = datetime.now(ZoneInfo("America/New_York")).strftime("%H:%M:%S ET")

            is_sim = self.session.data_mode == DataMode.SIMULATION
            data_delay_ms = 0
            entry = svc.get_entry(self.session.symbol, self.session.timeframe)
            if not is_sim and entry and entry.snapshot and entry.snapshot.timestamp:
                ts = entry.snapshot.timestamp
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                data_delay_ms = max(0, int((datetime.now(timezone.utc) - ts).total_seconds() * 1000))

            sim_progress: float | None = None
            sim_ticks: str | None = None
            sim_message = ""
            if is_sim:
                sim_st = svc.get_simulation_status(self.session.symbol)
                if sim_st:
                    sim_progress = sim_st.progress_pct
                    sim_ticks = f"{sim_st.cursor}/{sim_st.total_ticks}"
                    sim_message = sim_st.message

            connected = svc.connected

            return {
                "symbol": self.session.symbol,
                "timeframe": self.session.timeframe,
                "session": self.session.session,
                "data_mode": self.session.data_mode.value,
                "sim_playing": self.session.sim_playing,
                "sim_progress": sim_progress,
                "sim_ticks": sim_ticks,
                "sim_message": sim_message,
                "connected": connected,
                "connection_label": "CONNECTED" if connected else "DISCONNECTED",
                "data_label": "SIMULATION" if is_sim else "LIVE",
                "worker_label": "OK" if worker_ok else "ERR" if worker_ok is False else "NaN",
                "worker_ok": worker_ok,
                "uptime": f"{h:02d}:{m:02d}:{s:02d}",
                "time_et": now_et,
                "data_delay_ms": data_delay_ms,
                "is_simulation": is_sim,
                "symbols": self.registry.symbols(),
                "timeframes": list(TIMEFRAMES),
                "sessions": list(SESSIONS),
                "meta": _meta_dict(meta),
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
