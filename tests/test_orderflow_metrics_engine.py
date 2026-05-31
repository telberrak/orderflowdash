"""Order flow metrics engine tests."""

from __future__ import annotations

from datetime import datetime, timezone

from orderflowdash.data.market_state import Bar, ControlState, MarketSnapshot, Tick
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetricsEngine


def _snapshot(
    *,
    buy: float = 7000.0,
    sell: float = 3000.0,
    bars: list[Bar] | None = None,
    ticks: list[Tick] | None = None,
) -> MarketSnapshot:
    default_bars = [
        Bar(datetime(2025, 6, 2, 14, 0, tzinfo=timezone.utc), 5898.0, 5901.0, 5897.0, 5900.0, 900.0, 400.0, 300.0),
        Bar(datetime(2025, 6, 2, 14, 5, tzinfo=timezone.utc), 5900.0, 5902.0, 5899.0, 5901.0, 1200.0, 700.0, 200.0),
    ]
    return MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5901.0,
        buy_volume=buy,
        sell_volume=sell,
        delta=9999.0,
        cumulative_delta=15000.0,
        trade_count=500,
        avg_trade_size=8.0,
        bars=bars if bars is not None else default_bars,
        recent_ticks=ticks or [],
    )


def test_volume_math_is_consistent() -> None:
    result = OrderFlowMetricsEngine().analyze(_snapshot(buy=18420.0, sell=8760.0))

    assert result.delta == result.buy_volume - result.sell_volume
    assert result.buy_volume + result.sell_volume == 18420.0 + 8760.0
    assert round(result.buyer_control_pct + result.seller_control_pct, 1) == 100.0
    assert result.delta == 9660.0


def test_positive_delta_without_price_up_is_not_strong_buyers() -> None:
    flat_bars = [
        Bar(datetime(2025, 6, 2, 14, 0, tzinfo=timezone.utc), 5900.0, 5901.0, 5899.0, 5900.0, 900.0, 700.0, 200.0),
        Bar(datetime(2025, 6, 2, 14, 5, tzinfo=timezone.utc), 5900.0, 5901.0, 5899.0, 5900.0, 1200.0, 800.0, 200.0),
    ]
    result = OrderFlowMetricsEngine().analyze(_snapshot(buy=8000.0, sell=2000.0, bars=flat_bars))

    assert result.delta > 0
    assert result.control_state != ControlState.STRONG_BUYERS
    assert result.control_state == ControlState.WEAK_BUYERS


def test_strong_buyers_when_dominance_and_price_up() -> None:
    up_bars = [
        Bar(datetime(2025, 6, 2, 14, 0, tzinfo=timezone.utc), 5898.0, 5900.0, 5897.0, 5899.0, 900.0, 500.0, 300.0),
        Bar(datetime(2025, 6, 2, 14, 5, tzinfo=timezone.utc), 5899.0, 5903.0, 5898.0, 5902.0, 1200.0, 900.0, 200.0),
    ]
    ticks = [
        Tick(datetime(2025, 6, 2, 14, 5, i, tzinfo=timezone.utc), 5902.0, 1.0, "buy")
        for i in range(8)
    ] + [
        Tick(datetime(2025, 6, 2, 14, 5, i, tzinfo=timezone.utc), 5901.5, 1.0, "sell")
        for i in range(8, 12)
    ]
    result = OrderFlowMetricsEngine().analyze(
        _snapshot(buy=8000.0, sell=2000.0, bars=up_bars, ticks=ticks)
    )

    assert result.control_state == ControlState.STRONG_BUYERS


def test_strong_sellers_when_dominance_and_price_down() -> None:
    down_bars = [
        Bar(datetime(2025, 6, 2, 14, 0, tzinfo=timezone.utc), 5902.0, 5903.0, 5900.0, 5901.0, 900.0, 300.0, 500.0),
        Bar(datetime(2025, 6, 2, 14, 5, tzinfo=timezone.utc), 5901.0, 5901.5, 5897.0, 5898.0, 1200.0, 200.0, 900.0),
    ]
    ticks = [
        Tick(datetime(2025, 6, 2, 14, 5, i, tzinfo=timezone.utc), 5898.0, 1.0, "sell")
        for i in range(8)
    ] + [
        Tick(datetime(2025, 6, 2, 14, 5, i, tzinfo=timezone.utc), 5898.5, 1.0, "buy")
        for i in range(8, 12)
    ]
    result = OrderFlowMetricsEngine().analyze(
        _snapshot(buy=2000.0, sell=8000.0, bars=down_bars, ticks=ticks)
    )

    assert result.control_state == ControlState.STRONG_SELLERS


def test_weak_sellers_when_sellers_dominate_but_price_rises() -> None:
    up_bars = [
        Bar(datetime(2025, 6, 2, 14, 0, tzinfo=timezone.utc), 5898.0, 5900.0, 5897.0, 5899.0, 900.0, 300.0, 500.0),
        Bar(datetime(2025, 6, 2, 14, 5, tzinfo=timezone.utc), 5899.0, 5903.0, 5898.0, 5902.0, 1200.0, 200.0, 900.0),
    ]
    result = OrderFlowMetricsEngine().analyze(
        _snapshot(buy=2000.0, sell=8000.0, bars=up_bars)
    )

    assert result.control_state == ControlState.WEAK_SELLERS


def test_neutral_when_flow_is_balanced() -> None:
    result = OrderFlowMetricsEngine().analyze(_snapshot(buy=5200.0, sell=4800.0))

    assert result.control_state == ControlState.NEUTRAL
