"""DashboardContext simulation playback tests."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from orderflowdash.data.market_state import Bar, MarketSnapshot
from orderflowdash.models.data_mode import DataMode
from orderflowdash.settings import AppSettings, IBKRSettings
from orderflowdash.web.context import DashboardContext


def _snap(price: float = 5900.0) -> MarketSnapshot:
    return MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=price,
        timestamp=datetime(2025, 6, 2, 9, 0, tzinfo=timezone.utc),
        bars=[
            Bar(
                datetime(2025, 6, 2, 9, 0, tzinfo=timezone.utc),
                price,
                price + 1,
                price - 1,
                price + 0.5,
                1000,
            )
        ],
        data_source="simulation",
    )


@pytest.fixture
def ctx() -> DashboardContext:
    return DashboardContext(
        settings=AppSettings(ibkr=IBKRSettings(enabled=False)),
        data_mode=DataMode.SIMULATION,
    )


def test_chart_poll_advances_simulation_when_playing(ctx: DashboardContext) -> None:
    fake = MagicMock()
    fake.is_simulation = True
    snap2 = _snap(5901.0)
    fake.tick_simulation.return_value = MagicMock(snapshot=snap2)

    ctx.session.sim_playing = True
    with patch.object(ctx, "_ensure_service", return_value=fake):
        ctx.build_chart_payload()

    fake.tick_simulation.assert_called_once_with("ES", "5m")


def test_paused_reads_store_without_tick(ctx: DashboardContext) -> None:
    fake = MagicMock()
    fake.is_simulation = True
    snap = _snap()
    fake.get_entry.return_value = MagicMock(snapshot=snap)

    ctx.session.sim_playing = False
    with patch.object(ctx, "_ensure_service", return_value=fake):
        snap_out = ctx.get_snapshot()

    fake.tick_simulation.assert_not_called()
    assert snap_out.current_price == snap.current_price
