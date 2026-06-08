"""Header bar status resolution — connection, worker, market time."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from orderflowdash.data.market_state import MarketSnapshot
from orderflowdash.data.market_state_store import MarketStateEntry, WorkerHealth
from orderflowdash.models.data_mode import DataMode
from orderflowdash.models.instrument_metadata import InstrumentMetadata

_ET = ZoneInfo("America/New_York")
_CHICAGO = ZoneInfo("America/Chicago")

_CONNECTION_CSS = {
    "CONNECTED": "connected",
    "CONNECTED - NO DATA": "no-data",
    "DISCONNECTED": "disconnected",
}

_WORKER_CSS = {
    "OK": "ok",
    "LAGGING": "lagging",
    "STOPPED": "stopped",
}


def instrument_timezone(meta: InstrumentMetadata) -> ZoneInfo:
    exchange = (meta.exchange or "").upper()
    if exchange in {"CBOT", "CME", "COMEX", "NYMEX", "CFE"}:
        if meta.symbol.upper() in {"ZC", "ZS", "ZW"}:
            return _CHICAGO
        return _ET
    return _ET


def _has_market_data(snapshot: MarketSnapshot | None) -> bool:
    if snapshot is None:
        return False
    if snapshot.bars or snapshot.recent_ticks:
        return True
    return snapshot.current_price > 0


def resolve_connection_status(
    *,
    data_mode: DataMode,
    ibkr_connected: bool,
    market_data_active: bool,
) -> tuple[str, str]:
    if ibkr_connected and market_data_active:
        label = "CONNECTED"
    elif ibkr_connected and not market_data_active:
        label = "CONNECTED - NO DATA"
    else:
        label = "DISCONNECTED"
    return label, _CONNECTION_CSS[label]


def resolve_worker_status(
    *,
    worker_enabled: bool,
    health: WorkerHealth,
    entry: MarketStateEntry | None,
    last_fetch_at: datetime | None,
    now: datetime | None = None,
) -> tuple[str, str]:
    now = now or datetime.now(timezone.utc)
    running = health.running if worker_enabled else last_fetch_at is not None

    last_update: datetime | None = None
    if entry is not None:
        last_update = entry.updated_at
    if health.last_poll_at is not None:
        last_update = (
            health.last_poll_at
            if last_update is None
            else max(last_update, health.last_poll_at)
        )
    if last_fetch_at is not None:
        last_update = last_fetch_at if last_update is None else max(last_update, last_fetch_at)

    if not running:
        label = "STOPPED"
    elif last_update is None:
        label = "LAGGING"
    else:
        age = (now - last_update).total_seconds()
        label = "OK" if age <= 5.0 else "LAGGING"

    return label, _WORKER_CSS[label]


def format_market_time(
    snapshot: MarketSnapshot | None,
    meta: InstrumentMetadata,
    *,
    data_mode: DataMode,
) -> str:
    if snapshot is None or snapshot.timestamp is None:
        return "--:--:--"

    ts = snapshot.timestamp
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)

    tz = instrument_timezone(meta)
    local = ts.astimezone(tz)
    suffix = "ET" if tz == _ET else local.tzname() or "LOCAL"
    return f"{local.strftime('%H:%M:%S')} {suffix}"


def format_uptime(seconds: int) -> str:
    h, rem = divmod(max(0, seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"
