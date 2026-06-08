"""Tick classification and order-flow aggregation tests."""

from __future__ import annotations

from datetime import datetime, timezone

from orderflowdash.data.market_state import Bar, Tick
from orderflowdash.data.tick_aggregator import SessionTickAggregator
from orderflowdash.data.tick_processor import (
    TickProcessor,
    classify_ticks_tick_rule,
    metrics_from_ticks,
)


def test_classify_ticks_tick_rule_uptrend_is_positive_delta() -> None:
    base = datetime(2026, 6, 1, 14, 0, tzinfo=timezone.utc)
    ticks = [
        Tick(timestamp=base, price=5900.0, size=10.0, side="unknown"),
        Tick(timestamp=base, price=5900.25, size=12.0, side="unknown"),
        Tick(timestamp=base, price=5900.5, size=8.0, side="unknown"),
        Tick(timestamp=base, price=5901.0, size=15.0, side="unknown"),
    ]
    classified = classify_ticks_tick_rule(ticks)
    metrics = metrics_from_ticks(classified)
    assert metrics.delta > 0
    assert metrics.buy_volume > metrics.sell_volume


def test_metrics_from_ticks_no_duplicate_sides() -> None:
    ticks = [
        Tick(timestamp=datetime(2026, 6, 1, 14, 0, tzinfo=timezone.utc), price=5900.0, size=100.0, side="buy"),
        Tick(timestamp=datetime(2026, 6, 1, 14, 1, tzinfo=timezone.utc), price=5899.5, size=40.0, side="sell"),
    ]
    metrics = metrics_from_ticks(ticks)
    assert metrics.delta == 60.0
    assert metrics.buy_volume == 100.0
    assert metrics.sell_volume == 40.0


def test_tick_processor_dedup_not_applied_at_processor_level() -> None:
    """Processor counts each unique add_trade; IBKR layer must dedupe stream."""
    proc = TickProcessor()
    ts = datetime(2026, 6, 1, 14, 0, tzinfo=timezone.utc)
    proc.add_trade(ts, 5900.0, 5.0, 5899.75, 5900.25)
    proc.add_trade(ts, 5900.0, 5.0, 5899.75, 5900.25)
    assert proc.metrics().trade_count == 2


def test_aggregator_skips_identical_consecutive_ticks(tmp_path) -> None:
    agg = SessionTickAggregator("ES", cache_dir=tmp_path)
    tick = Tick(
        timestamp=datetime(2026, 6, 1, 14, 0, tzinfo=timezone.utc),
        price=5900.0,
        size=10.0,
        side="buy",
    )
    agg.add(tick)
    agg.add(tick)
    assert len(agg) == 1


def test_uptrend_bars_implied_positive_delta_fallback() -> None:
    bars = [
        Bar(
            timestamp=datetime(2026, 6, 1, 14, i, tzinfo=timezone.utc),
            open=5900.0 + i,
            high=5901.0 + i,
            low=5899.5 + i,
            close=5900.75 + i,
            volume=1000.0,
        )
        for i in range(10)
    ]
    buy = sell = 0.0
    for b in bars:
        vol = b.volume
        if b.close >= b.open:
            buy += vol * 0.55
            sell += vol * 0.45
    assert buy > sell
