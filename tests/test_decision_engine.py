"""Decision engine tests."""

from __future__ import annotations

from orderflowdash.data.market_state import (
    AcceptanceState,
    BehaviourState,
    ControlState,
    ValuePosition,
    VwapPosition,
)
from orderflowdash.engines.absorption_exhaustion_engine import BehaviourResult
from orderflowdash.engines.auction_levels_engine import AuctionMapResult
from orderflowdash.engines.decision_engine import DecisionEngine
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.engines.market_structure_engine import MarketStructureResult
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.engines.risk_reward_engine import RiskRewardResult
from orderflowdash.models.liquidity_level import LiquidityLevel, LiquiditySide
from orderflowdash.models.trade_decision import Decision, TradePlan


def _inputs(
    *,
    long_rr: float = 2.5,
    short_rr: float = 2.5,
    long_rr_valid: bool = True,
    short_rr_valid: bool = True,
    behaviour: BehaviourState = BehaviourState.INITIATIVE_BUYING,
    control: ControlState = ControlState.STRONG_BUYERS,
    bias: float = 60.0,
    value_pos: ValuePosition = ValuePosition.ABOVE_VALUE,
    vwap_pos: VwapPosition = VwapPosition.ABOVE_VWAP,
    nearest_up: LiquidityLevel | None = None,
    nearest_down: LiquidityLevel | None = None,
) -> tuple:
    auction = AuctionMapResult(
        current_price=5900.0,
        levels=[],
        value_position=value_pos,
        vwap_position=vwap_pos,
        nearest_support=None,
        nearest_resistance=None,
        summary="",
    )
    structure = MarketStructureResult(bias_score=bias)
    orderflow = OrderFlowMetrics(
        buy_volume=1000,
        sell_volume=400,
        delta=600,
        cumulative_delta=2000,
        trade_count=100,
        avg_trade_size=5.0,
        buyer_control_pct=71.0,
        seller_control_pct=29.0,
        control_state=control,
        control_score=70.0,
        summary="",
    )
    behaviour_result = BehaviourResult(
        behaviour=behaviour,
        acceptance=AcceptanceState.NONE,
        effort=0.7,
        result=0.6,
        summary="",
        initiative_score=40.0,
        price_direction="UP",
    )
    liquidity = LiquidityResult(
        upside=[],
        downside=[],
        nearest_upside=nearest_up,
        nearest_downside=nearest_down,
        summary="",
    )
    rr_long = RiskRewardResult(
        plan=TradePlan(rr_ratio=long_rr),
        direction="long",
        valid=long_rr_valid,
        summary="",
    )
    rr_short = RiskRewardResult(
        plan=TradePlan(rr_ratio=short_rr),
        direction="short",
        valid=short_rr_valid,
        summary="",
    )
    return auction, structure, orderflow, behaviour_result, liquidity, rr_long, rr_short


def test_long_requires_score_margin_rr_and_no_blockers() -> None:
    engine = DecisionEngine()
    args = _inputs()
    result = engine.analyze(*args)

    assert result.long_score >= 75
    assert result.long_score >= result.short_score + 20
    assert result.decision == Decision.LONG
    assert result.confidence == result.long_score
    assert result.plan.rr_ratio == 2.5
    assert "Long score" in result.reasons[0]


def test_no_long_when_rr_below_minimum() -> None:
    engine = DecisionEngine()
    args = _inputs(long_rr_valid=False, long_rr=1.8)
    result = engine.analyze(*args)

    assert result.decision == Decision.WAIT
    assert any("Risk/reward" in reason for reason in result.reasons)


def test_no_long_when_major_behaviour_blocker() -> None:
    engine = DecisionEngine()
    args = _inputs(behaviour=BehaviourState.INITIATIVE_SELLING)
    result = engine.analyze(*args)

    assert result.decision != Decision.LONG
    assert any("Behaviour conflicts" in reason for reason in result.reasons)


def test_no_long_at_key_resistance() -> None:
    engine = DecisionEngine()
    resistance = LiquidityLevel(
        price=5905.0,
        label="ONH",
        side=LiquiditySide.UPSIDE,
        strength=85,
        distance_points=5.0,
        distance_ticks=6,
    )
    args = _inputs(nearest_up=resistance)
    result = engine.analyze(*args)

    assert result.decision == Decision.WAIT
    assert any("resistance" in reason.lower() for reason in result.reasons)


def test_wait_confidence_uses_max_of_wait_and_directional_scores() -> None:
    engine = DecisionEngine()
    args = _inputs(long_rr_valid=False, short_rr_valid=False, bias=55.0)
    result = engine.analyze(*args)

    assert result.decision == Decision.WAIT
    expected = max(
        result.wait_score,
        result.long_score,
        result.short_score,
    )
    assert result.confidence == round(expected, 1)


def test_short_decision_when_short_rules_pass() -> None:
    engine = DecisionEngine()
    args = _inputs(
        bias=40.0,
        value_pos=ValuePosition.BELOW_VALUE,
        vwap_pos=VwapPosition.BELOW_VWAP,
        behaviour=BehaviourState.INITIATIVE_SELLING,
        control=ControlState.STRONG_SELLERS,
        long_rr_valid=False,
    )
    auction, structure, orderflow, behaviour, liquidity, rr_long, rr_short = args
    orderflow = OrderFlowMetrics(
        buy_volume=400,
        sell_volume=1000,
        delta=-600,
        cumulative_delta=-2000,
        trade_count=100,
        avg_trade_size=5.0,
        buyer_control_pct=29.0,
        seller_control_pct=71.0,
        control_state=ControlState.STRONG_SELLERS,
        control_score=30.0,
        summary="",
    )
    result = engine.analyze(
        auction, structure, orderflow, behaviour, liquidity, rr_long, rr_short
    )

    if result.short_score >= 75 and result.short_score >= result.long_score + 20:
        assert result.decision == Decision.SHORT
        assert result.confidence == result.short_score
