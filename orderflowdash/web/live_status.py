"""Connection / worker status from store + worker health only (never touches IBKR)."""

from __future__ import annotations

from orderflowdash.data.market_state import MarketSnapshot
from orderflowdash.data.market_state_store import WorkerHealth
from orderflowdash.models.data_mode import DataMode


def _has_market_data(snapshot: MarketSnapshot) -> bool:
    if snapshot.bars or snapshot.recent_ticks:
        return True
    return snapshot.current_price > 0


def live_connection_status(
    *,
    data_mode: DataMode,
    snapshot: MarketSnapshot,
    health: WorkerHealth,
    worker_enabled: bool,
) -> tuple[bool, bool]:
    """Derive connection flags without calling the IBKR client."""
    if data_mode == DataMode.SIMULATION:
        return snapshot.connected, _has_market_data(snapshot)

    if not worker_enabled:
        src = (snapshot.data_source or "").lower()
        if src == "ibkr" and snapshot.connected:
            return True, _has_market_data(snapshot)
        return False, snapshot.current_price > 0

    src = (snapshot.data_source or "").lower()
    if src == "pending":
        return health.running, False
    if src == "ibkr":
        if snapshot.connected is False:
            return health.running, False
        return True, _has_market_data(snapshot)
    if src.startswith("mock"):
        active = _has_market_data(snapshot)
        return active, active
    return health.running, snapshot.current_price > 0
