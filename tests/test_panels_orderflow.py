"""Order Flow Control panel tests."""

from __future__ import annotations

from datetime import datetime, timezone

from orderflowdash.data.market_state import Bar, MarketSnapshot
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics, OrderFlowMetricsEngine
from orderflowdash.ui.panels.orderflow_control import render_orderflow_panel


def _snapshot() -> MarketSnapshot:
    return MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5900.0,
        buy_volume=18420.0,
        sell_volume=8760.0,
        cumulative_delta=42300.0,
        trade_count=3482,
        avg_trade_size=7.8,
        bars=[
            Bar(datetime(2025, 6, 2, 14, 0, tzinfo=timezone.utc), 5898.0, 5901.0, 5897.0, 5900.0, 900.0, 400.0, 300.0),
            Bar(datetime(2025, 6, 2, 14, 5, tzinfo=timezone.utc), 5900.0, 5902.0, 5899.0, 5901.0, 1200.0, 700.0, 200.0),
        ],
    )


def _metrics() -> OrderFlowMetrics:
    return OrderFlowMetricsEngine().analyze(_snapshot())


def test_orderflow_panel_renders_metrics_and_bars() -> None:
    html = render_orderflow_panel(_metrics(), _snapshot())

    assert "of-panel" in html
    assert "BUY VOLUME" in html and "18,420" in html
    assert "SELL VOLUME" in html and "8,760" in html
    assert "+9,660" in html and "+42,300" in html
    assert "27,180" in html
    assert "3,482" in html
    assert "7.8" in html
    assert "68%" in html and "32%" in html
    assert "seg-bar" in html and "seg-bull" in html and "seg-bear" in html
    assert "STRONG BUYERS" in html
    assert "IMBALANCE" in html and "BUY SIDE" in html


def test_orderflow_panel_shows_trends() -> None:
    html = render_orderflow_panel(_metrics(), _snapshot())

    assert "DELTA TREND" in html
    assert "VOLUME TREND" in html
    assert "RISING" in html
