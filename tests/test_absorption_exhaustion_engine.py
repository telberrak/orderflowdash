"""Absorption / exhaustion behaviour classification tests."""

from __future__ import annotations

from datetime import datetime, timezone

from orderflowdash.data.market_state import Bar, BehaviourState, MarketSnapshot
from orderflowdash.engines.absorption_exhaustion_engine import AbsorptionExhaustionEngine
from orderflowdash.models.instrument_metadata import InstrumentRegistry


def _meta():
    return InstrumentRegistry.from_yaml().get("ES")


def _bars_up(*, move: float = 2.0, avg_range: float = 2.0) -> list[Bar]:
    base = 5900.0
    return [
        Bar(
            timestamp=datetime(2025, 6, 2, 14, i, tzinfo=timezone.utc),
            open=base,
            high=base + avg_range,
            low=base - 0.25,
            close=base + (move if i == 2 else 0.25),
            volume=1000,
            buy_volume=600,
            sell_volume=400,
        )
        for i in range(3)
    ]


def _bars_down(*, move: float = 2.0, avg_range: float = 2.0) -> list[Bar]:
    base = 5900.0
    return [
        Bar(
            timestamp=datetime(2025, 6, 2, 14, i, tzinfo=timezone.utc),
            open=base,
            high=base + 0.25,
            low=base - avg_range,
            close=base - (move if i == 2 else 0.25),
            volume=1000,
            buy_volume=400,
            sell_volume=600,
        )
        for i in range(3)
    ]


def _bars_flat(*, avg_range: float = 2.0) -> list[Bar]:
    base = 5900.0
    return [
        Bar(
            timestamp=datetime(2025, 6, 2, 14, i, tzinfo=timezone.utc),
            open=base,
            high=base + avg_range,
            low=base - avg_range,
            close=base,
            volume=1000,
            buy_volume=500,
            sell_volume=500,
        )
        for i in range(3)
    ]


def test_initiative_buying_requires_up_move_and_thresholds() -> None:
    engine = AbsorptionExhaustionEngine()
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5902.0,
        delta=800.0,
        buy_volume=1400.0,
        sell_volume=600.0,
        bars=_bars_up(move=2.0, avg_range=2.0),
    )
    result = engine.analyze(snap, _meta())
    assert result.effort >= 0.45
    assert result.result >= 0.55
    assert result.price_direction == "UP"
    assert result.behaviour == BehaviourState.INITIATIVE_BUYING


def test_no_initiative_buying_when_price_not_up() -> None:
    engine = AbsorptionExhaustionEngine()
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5900.0,
        delta=800.0,
        buy_volume=1400.0,
        sell_volume=600.0,
        bars=_bars_down(move=2.0, avg_range=2.0),
    )
    result = engine.analyze(snap, _meta())
    assert result.behaviour != BehaviourState.INITIATIVE_BUYING


def test_no_initiative_buying_when_effort_below_45_percent() -> None:
    engine = AbsorptionExhaustionEngine()
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5902.0,
        delta=200.0,
        buy_volume=1400.0,
        sell_volume=600.0,
        bars=_bars_up(move=2.0, avg_range=2.0),
    )
    result = engine.analyze(snap, _meta())
    assert result.effort < 0.45
    assert result.behaviour != BehaviourState.INITIATIVE_BUYING


def test_initiative_selling_requires_down_move() -> None:
    engine = AbsorptionExhaustionEngine()
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5898.0,
        delta=-800.0,
        buy_volume=600.0,
        sell_volume=1400.0,
        bars=_bars_down(move=2.0, avg_range=2.0),
    )
    result = engine.analyze(snap, _meta())
    assert result.behaviour == BehaviourState.INITIATIVE_SELLING


def test_seller_absorption_when_buy_delta_fails_to_advance() -> None:
    engine = AbsorptionExhaustionEngine()
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5900.0,
        delta=900.0,
        buy_volume=1450.0,
        sell_volume=550.0,
        bars=_bars_flat(avg_range=4.0),
    )
    result = engine.analyze(snap, _meta())
    assert result.effort >= 0.50
    assert result.result <= 0.25
    assert result.price_direction != "UP"
    assert result.behaviour == BehaviourState.SELLER_ABSORPTION


def test_buyer_absorption_when_sell_delta_fails_to_decline() -> None:
    engine = AbsorptionExhaustionEngine()
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5900.0,
        delta=-900.0,
        buy_volume=550.0,
        sell_volume=1450.0,
        bars=_bars_flat(avg_range=4.0),
    )
    result = engine.analyze(snap, _meta())
    assert result.behaviour == BehaviourState.BUYER_ABSORPTION
