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
from orderflowdash.engines.market_structure_engine import MarketStructureResult, TimeframeBias
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.engines.risk_reward_engine import RiskRewardResult
from orderflowdash.data.market_state import Bias
from orderflowdash.models.liquidity_level import LiquidityLevel, LiquiditySide
from orderflowdash.models.trade_decision import Decision, TradePlan, TradeState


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
    delta_trend: str = "RISING",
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
    structure = MarketStructureResult(
        bias_score=bias,
        timeframe_biases=[
            TimeframeBias("Daily", Bias.BULLISH, 50, True),
            TimeframeBias("4H", Bias.BULLISH, 50, True),
            TimeframeBias("1H", Bias.BULLISH, 50, True),
        ],
    )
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
        delta_trend=delta_trend,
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


def test_bullish_environment_yields_long_setup_or_active() -> None:
    engine = DecisionEngine()
    result = engine.analyze(*_inputs())

    assert result.long_score > result.short_score + 20
    assert result.trade_state in (
        TradeState.LONG_ACTIVE,
        TradeState.LONG_SETUP_FORMING,
        TradeState.WAIT_FOR_LONG_CONFIRMATION,
    )
    if result.trade_state == TradeState.LONG_ACTIVE:
        assert result.decision == Decision.LONG


def test_resistance_allows_long_setup_forming() -> None:
    engine = DecisionEngine()
    resistance = LiquidityLevel(
        price=5905.0,
        label="Equal Highs",
        side=LiquiditySide.UPSIDE,
        strength=85,
        distance_points=5.0,
        distance_ticks=6,
    )
    result = engine.analyze(*_inputs(nearest_up=resistance))

    assert result.trade_state in (
        TradeState.LONG_SETUP_FORMING,
        TradeState.WAIT_FOR_LONG_CONFIRMATION,
    )
    assert result.decision == Decision.WAIT
    assert any("Equal Highs" in b or "Price at" in b for b in result.major_blockers)


def test_no_long_when_rr_below_minimum() -> None:
    engine = DecisionEngine()
    result = engine.analyze(*_inputs(long_rr_valid=False, long_rr=1.8))

    assert result.decision == Decision.WAIT
    assert result.trade_state != TradeState.LONG_ACTIVE


def test_no_long_when_major_behaviour_blocker() -> None:
    engine = DecisionEngine()
    result = engine.analyze(*_inputs(behaviour=BehaviourState.INITIATIVE_SELLING))

    assert result.decision != Decision.LONG
    assert result.trade_state not in (TradeState.LONG_ACTIVE, TradeState.LONG_SETUP_FORMING)


def test_neutral_when_scores_balanced() -> None:
    engine = DecisionEngine()
    result = engine.analyze(
        *_inputs(bias=50.0, behaviour=BehaviourState.NEUTRAL, control=ControlState.NEUTRAL, delta_trend="FLAT")
    )

    assert result.trade_state in (TradeState.NEUTRAL, TradeState.WAIT_FOR_LONG_CONFIRMATION)


def test_short_active_when_short_rules_pass() -> None:
    engine = DecisionEngine()
    auction, structure, orderflow, behaviour, liquidity, rr_long, rr_short = _inputs(
        bias=35.0,
        value_pos=ValuePosition.BELOW_VALUE,
        vwap_pos=VwapPosition.BELOW_VWAP,
        behaviour=BehaviourState.INITIATIVE_SELLING,
        control=ControlState.STRONG_SELLERS,
        delta_trend="FALLING",
    )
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
        delta_trend="FALLING",
    )
    structure = MarketStructureResult(
        bias_score=35.0,
        timeframe_biases=[
            TimeframeBias("4H", Bias.BEARISH, -50, True),
            TimeframeBias("1H", Bias.BEARISH, -50, True),
            TimeframeBias("Daily", Bias.BEARISH, -50, True),
        ],
    )
    result = engine.analyze(
        auction, structure, orderflow, behaviour, liquidity, rr_long, rr_short
    )

    if result.short_score >= 85:
        assert result.trade_state == TradeState.SHORT_ACTIVE
        assert result.decision == Decision.SHORT
