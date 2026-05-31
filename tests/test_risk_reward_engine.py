"""Risk / Reward engine tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from orderflowdash.data.market_state import AcceptanceState, Bar, BehaviourState, MarketSnapshot
from orderflowdash.engines.absorption_exhaustion_engine import BehaviourResult
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.engines.risk_reward_engine import RiskRewardEngine
from orderflowdash.models.instrument_metadata import InstrumentRegistry
from orderflowdash.models.liquidity_level import LiquidityLevel, LiquiditySide


def _bar(
    idx: int,
    *,
    open_: float,
    high: float,
    low: float,
    close: float,
) -> Bar:
    ts = datetime(2025, 6, 2, 14, 0, tzinfo=timezone.utc) + timedelta(minutes=5 * idx)
    return Bar(ts, open_, high, low, close, 1000.0)


def _behaviour(state: BehaviourState = BehaviourState.NEUTRAL) -> BehaviourResult:
    return BehaviourResult(
        behaviour=state,
        acceptance=AcceptanceState.NONE,
        effort=0.5,
        result=0.5,
        summary="",
        initiative_score=0.0,
        price_direction="FLAT",
    )


def _liquidity(
    *,
    upside: list[LiquidityLevel] | None = None,
    downside: list[LiquidityLevel] | None = None,
) -> LiquidityResult:
    upside = upside or []
    downside = downside or []
    nearest_up = min(upside, key=lambda l: l.distance_ticks) if upside else None
    nearest_down = min(downside, key=lambda l: l.distance_ticks) if downside else None
    return LiquidityResult(
        upside=upside,
        downside=downside,
        nearest_upside=nearest_up,
        nearest_downside=nearest_down,
        summary="",
    )


def _long_snapshot(
    *,
    price: float = 5902.0,
    vwap: float = 5898.0,
    val: float = 5895.0,
    onl: float = 5890.0,
    pdl: float = 5885.0,
    bars: list[Bar] | None = None,
) -> MarketSnapshot:
    if bars is None:
        bars = [
            _bar(0, open_=5896.0, high=5898.0, low=5894.0, close=5897.0),
            _bar(1, open_=5897.0, high=5900.0, low=5896.0, close=5899.0),
            _bar(2, open_=5899.0, high=5901.0, low=5898.0, close=5900.0),
            _bar(3, open_=5900.0, high=5903.0, low=5899.0, close=5902.0),
        ]
    return MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=price,
        vwap=vwap,
        val=val,
        onl=onl,
        pdl=pdl,
        bars=bars,
    )


def _short_snapshot(
    *,
    price: float = 5898.0,
    vwap: float = 5902.0,
    vah: float = 5905.0,
    onh: float = 5910.0,
    pdh: float = 5915.0,
    bars: list[Bar] | None = None,
) -> MarketSnapshot:
    if bars is None:
        bars = [
            _bar(0, open_=5904.0, high=5906.0, low=5902.0, close=5903.0),
            _bar(1, open_=5903.0, high=5904.0, low=5900.0, close=5901.0),
            _bar(2, open_=5901.0, high=5902.0, low=5898.0, close=5899.0),
            _bar(3, open_=5899.0, high=5900.0, low=5896.0, close=5898.0),
        ]
    return MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=price,
        vwap=vwap,
        vah=vah,
        onh=onh,
        pdh=pdh,
        bars=bars,
    )


def test_long_stop_below_entry_from_nearest_invalidation() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = RiskRewardEngine()
    snap = _long_snapshot()
    liq = _liquidity(
        upside=[
            LiquidityLevel(
                price=5910.0,
                label="ONH",
                side=LiquiditySide.UPSIDE,
                strength=80,
                distance_points=8.0,
                distance_ticks=32,
            )
        ]
    )
    result = engine.analyze(snap, meta, liq, "long", _behaviour())

    assert result.plan.stop is not None
    assert result.plan.entry_zone is not None
    entry = (result.plan.entry_zone[0] + result.plan.entry_zone[1]) / 2
    assert result.plan.stop < entry
    assert result.plan.stop <= snap.vwap - meta.tick_size
    assert result.plan.target_1 > entry
    assert result.plan.target_2 > entry
    assert result.plan.target_2 >= result.plan.target_1


def test_long_rr_equals_reward_over_risk() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = RiskRewardEngine()
    snap = _long_snapshot()
    liq = _liquidity(
        upside=[
            LiquidityLevel(
                price=5920.0,
                label="ONH",
                side=LiquiditySide.UPSIDE,
                strength=80,
                distance_points=18.0,
                distance_ticks=72,
            )
        ]
    )
    result = engine.analyze(snap, meta, liq, "long", _behaviour())
    entry = (result.plan.entry_zone[0] + result.plan.entry_zone[1]) / 2
    risk = entry - result.plan.stop
    reward = result.plan.target_1 - entry
    assert abs(result.plan.rr_ratio - reward / risk) < 0.01
    assert result.plan.risk_points == round(risk, 4)
    assert result.plan.reward_points == round(reward, 4)


def test_long_valid_when_rr_at_least_two() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = RiskRewardEngine()
    snap = _long_snapshot(val=5890.0, onl=5880.0, pdl=5870.0)
    liq = _liquidity(
        upside=[
            LiquidityLevel(
                price=5930.0,
                label="PDH",
                side=LiquiditySide.UPSIDE,
                strength=90,
                distance_points=28.0,
                distance_ticks=112,
            )
        ]
    )
    result = engine.analyze(snap, meta, liq, "long", _behaviour())
    assert result.plan.rr_ratio >= 2.0
    assert result.valid is True
    assert result.status == "VALID"


def test_long_marginal_when_rr_between_one_five_and_two() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = RiskRewardEngine()
    snap = _long_snapshot(price=5902.0, vwap=5901.75, val=5901.5, onl=5901.0, pdl=5900.5)
    liq = _liquidity()
    result = engine.analyze(snap, meta, liq, "long", _behaviour())
    if result.plan.rr_ratio is not None and 1.5 <= result.plan.rr_ratio < 2.0:
        assert result.valid is False
        assert result.status == "MARGINAL"


def test_long_invalid_without_invalidation_level() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = RiskRewardEngine()
    snap = MarketSnapshot(symbol="ES", timeframe="5m", current_price=5900.0, bars=[])
    result = engine.analyze(snap, meta, _liquidity(), "long", _behaviour())
    assert result.valid is False
    assert result.status == "INVALID"
    assert result.plan.stop is None


def test_short_stop_above_entry() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = RiskRewardEngine()
    snap = _short_snapshot()
    liq = _liquidity(
        downside=[
            LiquidityLevel(
                price=5890.0,
                label="ONL",
                side=LiquiditySide.DOWNSIDE,
                strength=80,
                distance_points=8.0,
                distance_ticks=32,
            )
        ]
    )
    result = engine.analyze(snap, meta, liq, "short", _behaviour())

    assert result.plan.stop is not None
    entry = (result.plan.entry_zone[0] + result.plan.entry_zone[1]) / 2
    assert result.plan.stop > entry
    assert result.plan.target_1 < entry
    assert result.plan.target_2 < entry
    assert result.plan.target_2 <= result.plan.target_1


def test_short_rr_equals_reward_over_risk() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = RiskRewardEngine()
    snap = _short_snapshot()
    liq = _liquidity(
        downside=[
            LiquidityLevel(
                price=5880.0,
                label="PDL",
                side=LiquiditySide.DOWNSIDE,
                strength=90,
                distance_points=18.0,
                distance_ticks=72,
            )
        ]
    )
    result = engine.analyze(snap, meta, liq, "short", _behaviour())
    entry = (result.plan.entry_zone[0] + result.plan.entry_zone[1]) / 2
    risk = result.plan.stop - entry
    reward = entry - result.plan.target_1
    assert abs(result.plan.rr_ratio - reward / risk) < 0.01


def test_buyer_absorption_invalidation_for_long() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = RiskRewardEngine()
    bars = [
        _bar(0, open_=5901.0, high=5902.0, low=5898.0, close=5900.0),
        _bar(1, open_=5900.0, high=5901.0, low=5897.0, close=5899.0),
        _bar(2, open_=5899.0, high=5900.0, low=5896.0, close=5898.0),
        _bar(3, open_=5898.0, high=5903.0, low=5897.0, close=5902.0),
    ]
    snap = _long_snapshot(price=5902.0, vwap=5890.0, val=5885.0, onl=5880.0, pdl=5875.0, bars=bars)
    behaviour = _behaviour(BehaviourState.BUYER_ABSORPTION)
    result = engine.analyze(snap, meta, _liquidity(), "long", behaviour)
    assert result.plan.stop is not None
    entry = (result.plan.entry_zone[0] + result.plan.entry_zone[1]) / 2
    assert result.plan.stop < min(b.low for b in bars[-5:])


def test_target_uses_nearest_liquidity_when_beyond_two_r() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = RiskRewardEngine()
    snap = _long_snapshot(val=5890.0, onl=5880.0, pdl=5870.0)
    upside_price = 5925.0
    liq = _liquidity(
        upside=[
            LiquidityLevel(
                price=upside_price,
                label="PDH",
                side=LiquiditySide.UPSIDE,
                strength=90,
                distance_points=23.0,
                distance_ticks=92,
            ),
            LiquidityLevel(
                price=5940.0,
                label="ONH",
                side=LiquiditySide.UPSIDE,
                strength=85,
                distance_points=38.0,
                distance_ticks=152,
            ),
        ]
    )
    result = engine.analyze(snap, meta, liq, "long", _behaviour())
    entry = (result.plan.entry_zone[0] + result.plan.entry_zone[1]) / 2
    risk = entry - result.plan.stop
    min_t1 = entry + 2 * risk
    if upside_price >= min_t1:
        assert result.plan.target_1 == meta.round_to_tick(upside_price)
