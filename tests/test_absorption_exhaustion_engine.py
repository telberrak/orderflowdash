"""Directional effort vs result — behaviour engine tests."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from orderflowdash.data.market_state import Bar, BehaviourState, ControlState, MarketSnapshot
from orderflowdash.engines.absorption_exhaustion_engine import (
    BUYER_ABSORPTION_STATES,
    AbsorptionExhaustionEngine,
)
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.models.instrument_metadata import InstrumentRegistry


def _meta():
    return InstrumentRegistry.from_yaml().get("ES")


def _bars_with_move(
    *,
    direction: str,
    move: float = 2.0,
    avg_range: float = 2.0,
    count: int = 5,
) -> list[Bar]:
    base = 5900.0
    bars: list[Bar] = []
    for i in range(count):
        o = base + i * 0.1
        if direction == "up":
            c = o + (move if i == count - 1 else 0.2)
            h, l = c + 0.25, o - 0.25
        elif direction == "down":
            c = o - (move if i == count - 1 else 0.2)
            h, l = o + 0.25, c - 0.25
        else:
            c = o
            h, l = o + avg_range, o - avg_range
        bars.append(
            Bar(
                timestamp=datetime(2025, 6, 2, 14, i, tzinfo=timezone.utc),
                open=o,
                high=h,
                low=l,
                close=c,
                volume=1000,
                buy_volume=400,
                sell_volume=600,
            )
        )
    return bars


def _orderflow(*, buy: float, sell: float) -> OrderFlowMetrics:
    delta = buy - sell
    total = buy + sell
    buyer_pct = buy / total * 100 if total else 50
    return OrderFlowMetrics(
        buy_volume=buy,
        sell_volume=sell,
        delta=delta,
        cumulative_delta=delta,
        trade_count=100,
        avg_trade_size=total / 100,
        buyer_control_pct=buyer_pct,
        seller_control_pct=100 - buyer_pct,
        control_state=ControlState.STRONG_SELLERS if sell > buy else ControlState.STRONG_BUYERS,
        control_score=30.0 if sell > buy else 70.0,
        summary="test",
    )


def test_sellers_succeed_price_down() -> None:
    engine = AbsorptionExhaustionEngine()
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5898.0,
        delta=-900.0,
        buy_volume=550.0,
        sell_volume=1450.0,
        bars=_bars_with_move(direction="down", move=2.5),
    )
    result = engine.analyze(snap, _meta(), orderflow=_orderflow(buy=550, sell=1450))
    assert result.behaviour == BehaviourState.INITIATIVE_SELLING
    assert result.absorption == "None"
    assert result.result_score > 0


def test_sellers_absorbed_flat() -> None:
    engine = AbsorptionExhaustionEngine()
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5900.0,
        delta=-900.0,
        buy_volume=550.0,
        sell_volume=1450.0,
        bars=_bars_with_move(direction="flat", avg_range=4.0),
    )
    result = engine.analyze(snap, _meta(), orderflow=_orderflow(buy=550, sell=1450))
    assert result.behaviour == BehaviourState.BUYER_ABSORPTION
    assert result.absorption == "Buyer Absorbing Sellers"
    assert -20 <= result.result_score <= 20


def test_sellers_fail_while_price_rises() -> None:
    engine = AbsorptionExhaustionEngine()
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5904.0,
        delta=-900.0,
        buy_volume=550.0,
        sell_volume=1450.0,
        bars=_bars_with_move(direction="up", move=3.0),
    )
    result = engine.analyze(snap, _meta(), orderflow=_orderflow(buy=550, sell=1450))
    assert result.behaviour == BehaviourState.STRONG_BUYER_ABSORPTION
    assert result.absorption == "Buyer Absorbing Sellers"
    assert result.result_score < 0
    assert result.behaviour != BehaviourState.RESPONSIVE_SELLING
    assert result.behaviour != BehaviourState.INITIATIVE_SELLING


def test_buyers_succeed_price_up() -> None:
    engine = AbsorptionExhaustionEngine()
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5904.0,
        delta=900.0,
        buy_volume=1450.0,
        sell_volume=550.0,
        bars=_bars_with_move(direction="up", move=3.0),
    )
    result = engine.analyze(snap, _meta(), orderflow=_orderflow(buy=1450, sell=550))
    assert result.behaviour == BehaviourState.INITIATIVE_BUYING
    assert result.absorption == "None"
    assert result.result_score > 0


def test_buyers_absorbed_flat() -> None:
    engine = AbsorptionExhaustionEngine()
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5900.0,
        delta=900.0,
        buy_volume=1450.0,
        sell_volume=550.0,
        bars=_bars_with_move(direction="flat", avg_range=4.0),
    )
    result = engine.analyze(snap, _meta(), orderflow=_orderflow(buy=1450, sell=550))
    assert result.behaviour == BehaviourState.SELLER_ABSORPTION
    assert result.absorption == "Seller Absorbing Buyers"
    assert -20 <= result.result_score <= 20


def test_buyers_fail_while_price_falls() -> None:
    engine = AbsorptionExhaustionEngine()
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5896.0,
        delta=900.0,
        buy_volume=1450.0,
        sell_volume=550.0,
        bars=_bars_with_move(direction="down", move=3.0),
    )
    result = engine.analyze(snap, _meta(), orderflow=_orderflow(buy=1450, sell=550))
    assert result.behaviour == BehaviourState.STRONG_SELLER_ABSORPTION
    assert result.absorption == "Seller Absorbing Buyers"
    assert result.result_score < 0


def test_live_seller_dominance_uptrend_is_absorption_not_responsive_selling() -> None:
    """Regression: 71% sellers + rising price must not show Responsive Selling."""
    engine = AbsorptionExhaustionEngine()
    bars = _bars_with_move(direction="up", move=3.5, count=10)
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="1m",
        current_price=bars[-1].close,
        delta=-2748.0,
        buy_volume=1367.0,
        sell_volume=3381.0,
        bars=bars,
    )
    of = _orderflow(buy=1367, sell=3381)
    result = engine.analyze(snap, _meta(), orderflow=of)
    assert result.behaviour in BUYER_ABSORPTION_STATES
    assert result.result_score < 0
    assert result.dominant_side == "sellers"
