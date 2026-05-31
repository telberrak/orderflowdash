"""Trade scoring — long, short, and wait scores for decision + SCORES panel."""

from __future__ import annotations

from dataclasses import dataclass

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

MIN_RR = 2.0
SCORE_THRESHOLD = 75

INITIATIVE_LONG = {BehaviourState.INITIATIVE_BUYING}
INITIATIVE_SHORT = {BehaviourState.INITIATIVE_SELLING}
RESPONSIVE_LONG = {BehaviourState.RESPONSIVE_BUYING}
RESPONSIVE_SHORT = {BehaviourState.RESPONSIVE_SELLING}


@dataclass(frozen=True)
class TradeScores:
    long_score: float
    short_score: float
    wait_score: float


def _rr_ok(rr: RiskRewardResult) -> bool:
    if not rr.valid:
        return False
    ratio = rr.plan.rr_ratio
    return ratio is not None and ratio >= MIN_RR


def _reclaiming_vwap(behaviour: BehaviourResult, orderflow: OrderFlowMetrics) -> bool:
    return (
        behaviour.price_direction == "UP"
        and orderflow.delta > 0
        and behaviour.behaviour in INITIATIVE_LONG | RESPONSIVE_LONG
    )


def _rejecting_vwap(behaviour: BehaviourResult, orderflow: OrderFlowMetrics) -> bool:
    return (
        behaviour.price_direction == "DOWN"
        and orderflow.delta < 0
        and behaviour.behaviour in INITIATIVE_SHORT | RESPONSIVE_SHORT
    )


def _value_acceptance_long(behaviour: BehaviourResult, orderflow: OrderFlowMetrics) -> bool:
    return orderflow.control_state in (ControlState.STRONG_BUYERS, ControlState.WEAK_BUYERS) or (
        behaviour.behaviour in INITIATIVE_LONG | RESPONSIVE_LONG
    )


def _value_rejection_short(behaviour: BehaviourResult, orderflow: OrderFlowMetrics) -> bool:
    return orderflow.control_state in (ControlState.STRONG_SELLERS, ControlState.WEAK_SELLERS) or (
        behaviour.behaviour in INITIATIVE_SHORT | RESPONSIVE_SHORT
    )


def _behaviour_orderflow_conflict(
    orderflow: OrderFlowMetrics, behaviour: BehaviourResult
) -> bool:
    if orderflow.control_state in (ControlState.STRONG_BUYERS, ControlState.WEAK_BUYERS):
        return behaviour.behaviour in (
            BehaviourState.SELLER_ABSORPTION,
            BehaviourState.INITIATIVE_SELLING,
        )
    if orderflow.control_state in (ControlState.STRONG_SELLERS, ControlState.WEAK_SELLERS):
        return behaviour.behaviour in (
            BehaviourState.BUYER_ABSORPTION,
            BehaviourState.INITIATIVE_BUYING,
        )
    return False


def compute_long_score(
    auction: AuctionMapResult,
    structure: MarketStructureResult,
    orderflow: OrderFlowMetrics,
    behaviour: BehaviourResult,
    liquidity: LiquidityResult,
    rr_long: RiskRewardResult,
) -> float:
    score = 0.0

    bias = structure.bias_score if structure.bias_score is not None else 50.0
    if bias >= 55:
        score += min(18.0, (bias - 50) * 0.36)
    elif bias >= 50:
        score += 4.0

    if auction.vwap_position == VwapPosition.ABOVE_VWAP:
        score += 12.0
    elif auction.vwap_position == VwapPosition.BELOW_VWAP and _reclaiming_vwap(
        behaviour, orderflow
    ):
        score += 8.0

    if auction.value_position == ValuePosition.ABOVE_VALUE:
        score += 12.0
    elif auction.value_position == ValuePosition.INSIDE_VALUE and _value_acceptance_long(
        behaviour, orderflow
    ):
        score += 8.0

    if orderflow.control_state == ControlState.STRONG_BUYERS:
        score += 15.0
    elif orderflow.control_state == ControlState.WEAK_BUYERS:
        score += 8.0

    if behaviour.behaviour == BehaviourState.INITIATIVE_BUYING:
        score += 15.0
    elif behaviour.behaviour == BehaviourState.RESPONSIVE_BUYING:
        score += 6.0

    if behaviour.behaviour == BehaviourState.SELLER_ABSORPTION:
        score -= 18.0
    elif behaviour.behaviour != BehaviourState.BUYER_ABSORPTION:
        score += 8.0

    nearest = liquidity.nearest_upside
    if nearest is not None:
        if nearest.distance_ticks <= 40:
            score += 8.0
        elif nearest.distance_ticks <= 80:
            score += 4.0

    if _rr_ok(rr_long):
        score += 15.0
    elif rr_long.plan.rr_ratio is not None and rr_long.plan.rr_ratio >= 1.5:
        score += 5.0

    return max(0.0, min(100.0, score))


def compute_short_score(
    auction: AuctionMapResult,
    structure: MarketStructureResult,
    orderflow: OrderFlowMetrics,
    behaviour: BehaviourResult,
    liquidity: LiquidityResult,
    rr_short: RiskRewardResult,
) -> float:
    score = 0.0

    bias = structure.bias_score if structure.bias_score is not None else 50.0
    if bias <= 45:
        score += min(18.0, (50 - bias) * 0.36)
    elif bias <= 50:
        score += 4.0

    if auction.vwap_position == VwapPosition.BELOW_VWAP:
        score += 12.0
    elif auction.vwap_position == VwapPosition.ABOVE_VWAP and _rejecting_vwap(
        behaviour, orderflow
    ):
        score += 8.0

    if auction.value_position == ValuePosition.BELOW_VALUE:
        score += 12.0
    elif auction.value_position == ValuePosition.INSIDE_VALUE and _value_rejection_short(
        behaviour, orderflow
    ):
        score += 8.0

    if orderflow.control_state == ControlState.STRONG_SELLERS:
        score += 15.0
    elif orderflow.control_state == ControlState.WEAK_SELLERS:
        score += 8.0

    if behaviour.behaviour == BehaviourState.INITIATIVE_SELLING:
        score += 15.0
    elif behaviour.behaviour == BehaviourState.RESPONSIVE_SELLING:
        score += 6.0

    if behaviour.behaviour == BehaviourState.BUYER_ABSORPTION:
        score -= 18.0
    elif behaviour.behaviour != BehaviourState.SELLER_ABSORPTION:
        score += 8.0

    nearest = liquidity.nearest_downside
    if nearest is not None:
        if nearest.distance_ticks <= 40:
            score += 8.0
        elif nearest.distance_ticks <= 80:
            score += 4.0

    if _rr_ok(rr_short):
        score += 15.0
    elif rr_short.plan.rr_ratio is not None and rr_short.plan.rr_ratio >= 1.5:
        score += 5.0

    return max(0.0, min(100.0, score))


def compute_wait_score(
    long_score: float,
    short_score: float,
    auction: AuctionMapResult,
    orderflow: OrderFlowMetrics,
    behaviour: BehaviourResult,
    liquidity: LiquidityResult,
    rr_long: RiskRewardResult,
    rr_short: RiskRewardResult,
    *,
    long_blockers: list[str] | None = None,
    short_blockers: list[str] | None = None,
) -> float:
    score = 0.0
    gap = abs(long_score - short_score)
    top = max(long_score, short_score)

    score += max(0.0, 18.0 - gap * 0.35)

    if top < SCORE_THRESHOLD:
        score += 10.0 + (SCORE_THRESHOLD - top) * 0.25
    if top < 60:
        score += 8.0

    if gap < 20:
        score += 10.0
    if gap < 10:
        score += 6.0

    long_rr = _rr_ok(rr_long)
    short_rr = _rr_ok(rr_short)
    if not long_rr and not short_rr:
        score += 18.0
    else:
        if not long_rr:
            score += 8.0
        if not short_rr:
            score += 8.0

    blockers = (long_blockers or []) + (short_blockers or [])
    if blockers:
        score += min(22.0, 6.0 * len(blockers))

    if _behaviour_orderflow_conflict(orderflow, behaviour):
        score += 12.0

    for nearest in (liquidity.nearest_upside, liquidity.nearest_downside):
        if nearest and 8 < nearest.distance_ticks <= 40:
            if behaviour.acceptance == AcceptanceState.NONE:
                score += 10.0
            break

    if long_score > short_score and behaviour.behaviour == BehaviourState.SELLER_ABSORPTION:
        score += 14.0
    elif short_score > long_score and behaviour.behaviour == BehaviourState.BUYER_ABSORPTION:
        score += 14.0

    if behaviour.effort >= 0.55 and behaviour.result <= 0.20:
        score += 10.0

    if auction.vwap_position is None:
        score += 8.0

    if behaviour.acceptance in (
        AcceptanceState.FAILED_AUCTION,
        AcceptanceState.REJECTED_BREAKOUT,
    ):
        score += 8.0

    return max(0.0, min(100.0, score))


def compute_trade_scores(
    auction: AuctionMapResult,
    structure: MarketStructureResult,
    orderflow: OrderFlowMetrics,
    behaviour: BehaviourResult,
    liquidity: LiquidityResult,
    rr_long: RiskRewardResult,
    rr_short: RiskRewardResult,
    *,
    long_blockers: list[str] | None = None,
    short_blockers: list[str] | None = None,
) -> TradeScores:
    long_score = compute_long_score(
        auction, structure, orderflow, behaviour, liquidity, rr_long
    )
    short_score = compute_short_score(
        auction, structure, orderflow, behaviour, liquidity, rr_short
    )
    wait = compute_wait_score(
        long_score,
        short_score,
        auction,
        orderflow,
        behaviour,
        liquidity,
        rr_long,
        rr_short,
        long_blockers=long_blockers,
        short_blockers=short_blockers,
    )
    return TradeScores(
        long_score=round(long_score, 1),
        short_score=round(short_score, 1),
        wait_score=round(wait, 1),
    )
