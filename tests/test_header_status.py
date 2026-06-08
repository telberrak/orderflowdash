"""Header bar status resolution tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from orderflowdash.data.market_state import Bar, MarketSnapshot
from orderflowdash.data.market_state_store import MarketStateEntry, WorkerHealth
from orderflowdash.models.data_mode import DataMode
from orderflowdash.models.instrument_metadata import InstrumentRegistry
from orderflowdash.web.header_status import (
    format_market_time,
    format_uptime,
    resolve_connection_status,
    resolve_worker_status,
)
from orderflowdash.web.panels import SESSIONS, TIMEFRAME_OPTIONS, header_instruments
from orderflowdash.web.timeframes import display_timeframe, normalize_timeframe


def test_connection_status_rules() -> None:
    label, css = resolve_connection_status(
        data_mode=DataMode.LIVE,
        ibkr_connected=True,
        market_data_active=True,
    )
    assert label == "CONNECTED"
    assert css == "connected"

    label, css = resolve_connection_status(
        data_mode=DataMode.LIVE,
        ibkr_connected=True,
        market_data_active=False,
    )
    assert label == "CONNECTED - NO DATA"
    assert css == "no-data"

    label, css = resolve_connection_status(
        data_mode=DataMode.LIVE,
        ibkr_connected=False,
        market_data_active=False,
    )
    assert label == "DISCONNECTED"
    assert css == "disconnected"


def test_worker_status_rules() -> None:
    now = datetime(2025, 6, 2, 14, 0, 0, tzinfo=timezone.utc)
    health = WorkerHealth(running=True, last_poll_at=now)
    entry = MarketStateEntry(
        snapshot=MarketSnapshot(symbol="ES", timeframe="5m", current_price=5900.0),
        bundle=None,
        updated_at=now,
    )
    label, css = resolve_worker_status(
        worker_enabled=True,
        health=health,
        entry=entry,
        last_fetch_at=now,
        now=now + timedelta(seconds=1),
    )
    assert label == "OK"
    assert css == "ok"

    label, css = resolve_worker_status(
        worker_enabled=True,
        health=health,
        entry=entry,
        last_fetch_at=now,
        now=now + timedelta(seconds=6),
    )
    assert label == "LAGGING"
    assert css == "lagging"

    health_stopped = WorkerHealth(running=False)
    label, css = resolve_worker_status(
        worker_enabled=True,
        health=health_stopped,
        entry=None,
        last_fetch_at=None,
        now=now,
    )
    assert label == "STOPPED"
    assert css == "stopped"


def test_market_time_uses_snapshot_in_simulation() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5900.0,
        timestamp=datetime(2025, 6, 2, 13, 30, 0, tzinfo=timezone.utc),
        bars=[Bar(datetime(2025, 6, 2, 13, 30, tzinfo=timezone.utc), 5900, 5901, 5899, 5900.5, 100)],
    )
    label = format_market_time(snap, meta, data_mode=DataMode.SIMULATION)
    assert "09:30:00" in label
    assert "ET" in label


def test_timeframe_aliases() -> None:
    assert normalize_timeframe("D") == "Daily"
    assert display_timeframe("Daily") == "D"
    assert "D" in TIMEFRAME_OPTIONS


def test_header_instruments_order() -> None:
    symbols = header_instruments(InstrumentRegistry.from_yaml().symbols())
    assert symbols[0] == "ES"
    assert "6E" in symbols


def test_sessions_list() -> None:
    assert "NY Open" in SESSIONS
    assert "Full Session" in SESSIONS


def test_format_uptime() -> None:
    assert format_uptime(3661) == "01:01:01"
