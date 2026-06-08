"""Trade scoring engine tests."""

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
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.engines.market_structure_engine import MarketStructureResult
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.engines.risk_reward_engine import RiskRewardResult
from orderflowdash.engines.trade_scoring import (
    compute_long_score,
    compute_short_score,
    compute_trade_scores,
    compute_wait_score,
)
from orderflowdash.models.liquidity_level import LiquidityLevel, LiquiditySide
from orderflowdash.models.trade_decision import TradePlan


def _base_inputs(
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
    acceptance: AcceptanceState = AcceptanceState.NONE,
    effort: float = 0.7,
    result: float = 0.6,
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
        acceptance=acceptance,
        effort=effort,
        result=result,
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


def test_long_score_higher_with_bullish_inputs() -> None:
    auction, structure, orderflow, behaviour, liquidity, rr_long, rr_short = _base_inputs()
    long_score, _ = compute_long_score(
        auction, structure, orderflow, behaviour, liquidity, rr_long
    )
    short_score, _ = compute_short_score(
        auction, structure, orderflow, behaviour, liquidity, rr_short
    )
    assert long_score > short_score
    assert long_score >= 60


def test_short_score_higher_with_bearish_inputs() -> None:
    auction, structure, orderflow, behaviour, liquidity, rr_long, rr_short = _base_inputs(
        bias=40.0,
        value_pos=ValuePosition.BELOW_VALUE,
        vwap_pos=VwapPosition.BELOW_VWAP,
        behaviour=BehaviourState.INITIATIVE_SELLING,
        control=ControlState.STRONG_SELLERS,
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
    )
    behaviour = BehaviourResult(
        behaviour=BehaviourState.INITIATIVE_SELLING,
        acceptance=AcceptanceState.NONE,
        effort=0.7,
        result=0.6,
        summary="",
        initiative_score=40.0,
        price_direction="DOWN",
    )
    long_score, _ = compute_long_score(
        auction, structure, orderflow, behaviour, liquidity, rr_long
    )
    short_score, _ = compute_short_score(
        auction, structure, orderflow, behaviour, liquidity, rr_short
    )
    assert short_score > long_score


def test_wait_score_not_only_gap_formula() -> None:
    auction, structure, orderflow, behaviour, liquidity, rr_long, rr_short = _base_inputs(
        long_rr_valid=False,
        short_rr_valid=False,
        bias=50.0,
        value_pos=ValuePosition.INSIDE_VALUE,
        behaviour=BehaviourState.NEUTRAL,
        control=ControlState.NEUTRAL,
    )
    scores = compute_trade_scores(
        auction, structure, orderflow, behaviour, liquidity, rr_long, rr_short
    )
    gap_only = round(100 - abs(scores.long_score - scores.short_score), 1)
    assert scores.wait_score != gap_only


def test_wait_score_increases_with_blockers_and_poor_rr() -> None:
    auction, structure, orderflow, behaviour, liquidity, rr_long, rr_short = _base_inputs(
        long_rr_valid=False,
        short_rr_valid=False,
    )
    base_wait = compute_wait_score(
        55.0,
        52.0,
        auction,
        orderflow,
        behaviour,
        liquidity,
        rr_long,
        rr_short,
    )
    blocked_wait = compute_wait_score(
        55.0,
        52.0,
        auction,
        orderflow,
        behaviour,
        liquidity,
        rr_long,
        rr_short,
        long_blockers=["Behaviour conflicts with long direction"],
        short_blockers=["Order flow favours buyers"],
    )
    assert blocked_wait > base_wait


def test_wait_score_increases_when_scores_balanced() -> None:
    auction, structure, orderflow, behaviour, liquidity, rr_long, rr_short = _base_inputs(
        bias=50.0,
        value_pos=ValuePosition.INSIDE_VALUE,
        vwap_pos=VwapPosition.ABOVE_VWAP,
        behaviour=BehaviourState.NEUTRAL,
        control=ControlState.NEUTRAL,
        long_rr_valid=False,
        short_rr_valid=False,
    )
    scores = compute_trade_scores(
        auction, structure, orderflow, behaviour, liquidity, rr_long, rr_short
    )
    assert scores.wait_score > scores.long_score
    assert scores.wait_score > scores.short_score


def test_seller_absorption_penalizes_long_score() -> None:
    auction, structure, orderflow, behaviour, liquidity, rr_long, rr_short = _base_inputs()
    clean, _ = compute_long_score(
        auction, structure, orderflow, behaviour, liquidity, rr_long
    )
    absorbed = BehaviourResult(
        behaviour=BehaviourState.SELLER_ABSORPTION,
        acceptance=AcceptanceState.NONE,
        effort=0.7,
        result=0.15,
        summary="",
        initiative_score=10.0,
        price_direction="UP",
    )
    penalized, _ = compute_long_score(
        auction, structure, orderflow, absorbed, liquidity, rr_long
    )
    assert penalized < clean
