"""Live mode integration tests."""

from __future__ import annotations

import os
import time
from datetime import datetime, timezone

import pytest

from orderflowdash.models.data_mode import DataMode
from orderflowdash.settings import AppSettings, IBKRSettings
from orderflowdash.web.context import DashboardContext


def _wait_for_live_snapshot(ctx: DashboardContext, timeout_sec: float = 5.0):
    deadline = time.time() + timeout_sec
    snap = ctx.get_snapshot()
    while snap.data_source == "pending" and time.time() < deadline:
        time.sleep(0.05)
        snap = ctx.get_snapshot()
    return snap


def test_live_mode_mock_feed() -> None:
    settings = AppSettings(ibkr=IBKRSettings(enabled=False))
    ctx = DashboardContext(settings=settings)
    ctx.apply_control({"action": "set_live"})

    snap = _wait_for_live_snapshot(ctx)
    state = ctx.build_state()

    assert state["data_mode"] == "live"
    assert state["data_label"] == "LIVE"
    assert state["is_simulation"] is False
    assert state["connection_label"] == "CONNECTED"
    assert snap.current_price > 0
    assert snap.bars


def test_live_mode_uses_system_market_time_not_replay() -> None:
    settings = AppSettings(ibkr=IBKRSettings(enabled=False))
    ctx = DashboardContext(settings=settings)
    ctx.apply_control({"action": "set_live"})
    snap = _wait_for_live_snapshot(ctx)
    state = ctx.build_state()

    assert snap.timestamp is not None
    ts = snap.timestamp
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    age_sec = abs((datetime.now(timezone.utc) - ts).total_seconds())
    assert age_sec < 120
    assert "ET" in state["market_time"]


def test_live_to_simulation_switch() -> None:
    settings = AppSettings(ibkr=IBKRSettings(enabled=False))
    ctx = DashboardContext(settings=settings)
    ctx.apply_control({"action": "set_live"})
    ctx.apply_control({"action": "set_simulation"})

    state = ctx.build_state()
    assert state["data_mode"] == "simulation"
    assert state["data_label"] == "SIMULATION"
    assert state["is_simulation"] is True


@pytest.mark.skipif(
    os.environ.get("ORDERFLOWDASH_USE_IBKR", "").strip().lower() not in ("1", "true", "yes"),
    reason="Set ORDERFLOWDASH_USE_IBKR=1 to run IBKR live integration test",
)
def test_live_mode_ibkr_feed_when_enabled() -> None:
    settings = AppSettings(ibkr=IBKRSettings(enabled=True))
    ctx = DashboardContext(settings=settings)
    ctx.apply_control({"action": "set_live"})

    snap = ctx.get_snapshot()
    assert snap.data_source == "ibkr"
    assert snap.connected is True
