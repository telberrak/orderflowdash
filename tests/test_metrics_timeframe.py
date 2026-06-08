"""Timeframe-scoped delta tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from orderflowdash.data.bar_builder import build_bars_from_ticks
from orderflowdash.data.market_state import Tick
from orderflowdash.data.tick_processor import (
    cumulative_delta_from_bars,
    metrics_for_timeframe,
)


def _tick(ts: datetime, price: float, size: float, side: str = "unknown") -> Tick:
    return Tick(timestamp=ts, price=price, size=size, side=side)


def test_delta_is_current_5m_bar_only() -> None:
    base = datetime(2026, 6, 1, 14, 0, tzinfo=timezone.utc)
    ticks: list[Tick] = []
    # prior 5m bar — sells
    for i in range(3):
        ticks.append(_tick(base + timedelta(minutes=i), 5900.0, 50.0, "sell"))
    # current 5m bar — buys only
    cur_open = base + timedelta(minutes=5)
    for i in range(4):
        ticks.append(_tick(cur_open + timedelta(minutes=i), 5900.0 + i * 0.25, 40.0, "buy"))

    bars = build_bars_from_ticks(ticks, "5m", timezone_name="UTC")
    metrics = metrics_for_timeframe(ticks, "5m", bars, timezone_name="UTC", min_ticks=3)

    assert metrics.delta == 160.0  # 4 * 40 buy, current bar only
    assert metrics.cumulative_delta == -150.0 + 160.0  # -150 prior bar + 160 current


def test_cumulative_delta_sums_chart_bars() -> None:
    base = datetime(2026, 6, 1, 14, 0, tzinfo=timezone.utc)
    ticks = [
        _tick(base, 5900.0, 100.0, "buy"),
        _tick(base + timedelta(minutes=5), 5899.0, 80.0, "sell"),
        _tick(base + timedelta(minutes=10), 5901.0, 60.0, "buy"),
    ]
    bars = build_bars_from_ticks(ticks, "5m", timezone_name="UTC")
    metrics = metrics_for_timeframe(ticks, "5m", bars, timezone_name="UTC", min_ticks=1)
    assert metrics.cumulative_delta == cumulative_delta_from_bars(bars)
