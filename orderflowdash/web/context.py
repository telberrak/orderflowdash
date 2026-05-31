"""Dashboard session + DataService wiring for the web UI."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from orderflowdash.data.data_provider import DataService
from orderflowdash.models.data_mode import DataMode
from orderflowdash.models.instrument_metadata import InstrumentMetadata, InstrumentRegistry
from orderflowdash.settings import AppSettings, load_settings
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
            elif action == "set_live":
                self.session.data_mode = DataMode.LIVE
                self.session.sim_playing = False
                self._service_key = None
            elif action == "play":
                self.session.sim_playing = True
            elif action == "pause":
                self.session.sim_playing = False
            elif action == "stop":
                self.session.sim_playing = False
                svc = self._ensure_service()
                if svc.is_simulation:
                    svc.reset_simulation(self.session.symbol)

            svc = self._ensure_service()
            svc.update_subscription(self.session.symbol, self.session.timeframe)
            svc.set_simulation_playing(self.session.sim_playing)

            if svc.is_simulation:
                if self.session.sim_playing:
                    svc.tick_simulation(self.session.symbol, self.session.timeframe)
                else:
                    entry = svc.get_entry(self.session.symbol, self.session.timeframe)
                    if not entry or not entry.bundle:
                        svc.refresh_simulation(self.session.symbol, self.session.timeframe)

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

            data_delay_ms = 0
            entry = svc.get_entry(self.session.symbol, self.session.timeframe)
            if entry and entry.snapshot and entry.snapshot.timestamp:
                ts = entry.snapshot.timestamp
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                data_delay_ms = max(0, int((datetime.now(timezone.utc) - ts).total_seconds() * 1000))

            is_sim = self.session.data_mode == DataMode.SIMULATION
            connected = svc.connected

            return {
                "symbol": self.session.symbol,
                "timeframe": self.session.timeframe,
                "session": self.session.session,
                "data_mode": self.session.data_mode.value,
                "sim_playing": self.session.sim_playing,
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
