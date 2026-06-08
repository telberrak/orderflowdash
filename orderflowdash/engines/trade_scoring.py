"""Trade scoring — weighted components for long, short, and wait."""

from __future__ import annotations

from dataclasses import dataclass, field

from orderflowdash.data.market_state import (
    AcceptanceState,
    BehaviourState,
    Bias,
    ControlState,
    ValuePosition,
    VwapPosition,
)
from orderflowdash.engines.absorption_exhaustion_engine import (
    BUYER_ABSORPTION_STATES,
    SELLER_ABSORPTION_STATES,
    BehaviourResult,
)
from orderflowdash.engines.auction_levels_engine import AuctionMapResult
from orderflowdash.engines.conflict_engine import ConflictResult
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.engines.market_structure_engine import MarketStructureResult
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.engines.reversal_continuation_engine import ReversalContinuationResult
from orderflowdash.engines.risk_reward_engine import RiskRewardResult

MIN_RR = 2.0
SCORE_THRESHOLD = 75
SCORE_MARGIN = 20

WEIGHTS = {
    "behaviour": 0.25,
    "orderflow": 0.20,
    "acceptance": 0.20,
    "htf": 0.15,
    "liquidity": 0.10,
    "probability": 0.10,
}

INITIATIVE_LONG = {BehaviourState.INITIATIVE_BUYING, BehaviourState.RESPONSIVE_BUYING}
INITIATIVE_SHORT = {BehaviourState.INITIATIVE_SELLING, BehaviourState.RESPONSIVE_SELLING}


@dataclass(frozen=True)
class TradeScores:
    long_score: float
    short_score: float
    wait_score: float
    long_components: dict[str, float] = field(default_factory=dict)
    short_components: dict[str, float] = field(default_factory=dict)


def _rr_ok(rr: RiskRewardResult) -> bool:
    if not rr.valid:
        return False
    ratio = rr.plan.rr_ratio
    return ratio is not None and ratio >= MIN_RR


def _clamp(v: float) -> float:
    return max(0.0, min(100.0, v))


def _htf_bullish_count(structure: MarketStructureResult) -> int:
    return sum(
        1 for row in structure.timeframe_biases if row.data_available and row.bias == Bias.BULLISH
    )


def _htf_bearish_count(structure: MarketStructureResult) -> int:
    return sum(
        1 for row in structure.timeframe_biases if row.data_available and row.bias == Bias.BEARISH
    )


def _structure_long(structure: MarketStructureResult) -> float:
    bias = structure.bias_score if structure.bias_score is not None else 50.0
    score = max(0.0, (bias - 50) * 2.0)
    bull = _htf_bullish_count(structure)
    if bull >= 4:
        score += 25.0
    elif bull >= 3:
        score += 15.0
    elif bull >= 2:
        score += 8.0
    return _clamp(score)


def _structure_short(structure: MarketStructureResult) -> float:
    bias = structure.bias_score if structure.bias_score is not None else 50.0
    score = max(0.0, (50 - bias) * 2.0)
    bear = _htf_bearish_count(structure)
    if bear >= 4:
        score += 25.0
    elif bear >= 3:
        score += 15.0
    elif bear >= 2:
        score += 8.0
    return _clamp(score)


def _acceptance_long(behaviour: BehaviourResult, auction: AuctionMapResult) -> float:
    if behaviour.acceptance == AcceptanceState.ACCEPTED_BREAKOUT:
        return 95.0
    if behaviour.acceptance == AcceptanceState.REJECTED_BREAKOUT:
        return 15.0
    if behaviour.acceptance == AcceptanceState.FAILED_AUCTION:
        return 10.0
    if auction.vwap_position == VwapPosition.ABOVE_VWAP:
        return 75.0
    if auction.value_position == ValuePosition.ABOVE_VALUE:
        return 70.0
    if auction.value_position == ValuePosition.INSIDE_VALUE:
        return 50.0
    return 35.0


def _acceptance_short(behaviour: BehaviourResult, auction: AuctionMapResult) -> float:
    if behaviour.acceptance == AcceptanceState.ACCEPTED_BREAKOUT:
        return 90.0
    if behaviour.acceptance == AcceptanceState.REJECTED_BREAKOUT:
        return 20.0
    if behaviour.acceptance == AcceptanceState.FAILED_AUCTION:
        return 10.0
    if auction.vwap_position == VwapPosition.BELOW_VWAP:
        return 75.0
    if auction.value_position == ValuePosition.BELOW_VALUE:
        return 70.0
    if auction.value_position == ValuePosition.INSIDE_VALUE:
        return 50.0
    return 35.0


def _probability_long(reversal: ReversalContinuationResult | None) -> float:
    if reversal is None:
        return 50.0
    if reversal.primary_key == "none":
        return 45.0
    if reversal.primary_key in ("bull_cont", "bull_rev"):
        return min(100.0, 40.0 + reversal.confidence_pct * 0.6)
    if reversal.primary_key in ("bear_cont", "bear_rev"):
        return max(0.0, 30.0 - reversal.confidence_pct * 0.3)
    return 50.0


def _probability_short(reversal: ReversalContinuationResult | None) -> float:
    if reversal is None:
        return 50.0
    if reversal.primary_key == "none":
        return 45.0
    if reversal.primary_key in ("bear_cont", "bear_rev"):
        return min(100.0, 40.0 + reversal.confidence_pct * 0.6)
    if reversal.primary_key in ("bull_cont", "bull_rev"):
        return max(0.0, 30.0 - reversal.confidence_pct * 0.3)
    return 50.0


def _orderflow_long(orderflow: OrderFlowMetrics) -> float:
    if orderflow.control_state == ControlState.STRONG_BUYERS:
        return 95.0
    if orderflow.control_state == ControlState.WEAK_BUYERS:
        return 70.0
    if orderflow.control_state == ControlState.NEUTRAL:
        return 45.0
    if orderflow.control_state == ControlState.WEAK_SELLERS:
        return 25.0
    return 5.0


def _orderflow_short(orderflow: OrderFlowMetrics) -> float:
    if orderflow.control_state == ControlState.STRONG_SELLERS:
        return 95.0
    if orderflow.control_state == ControlState.WEAK_SELLERS:
        return 70.0
    if orderflow.control_state == ControlState.NEUTRAL:
        return 45.0
    if orderflow.control_state == ControlState.WEAK_BUYERS:
        return 25.0
    return 5.0


def _behaviour_long(behaviour: BehaviourResult) -> float:
    b = behaviour.behaviour
    if b == BehaviourState.INITIATIVE_BUYING:
        base = 95.0
    elif b == BehaviourState.RESPONSIVE_BUYING:
        base = 75.0
    elif b in SELLER_ABSORPTION_STATES:
        base = 15.0
    elif b in BUYER_ABSORPTION_STATES:
        base = 70.0
    elif b in INITIATIVE_SHORT:
        base = 10.0
    else:
        base = 40.0
    strength = getattr(behaviour, "absorption_strength", 0.0) or 0.0
    if b in SELLER_ABSORPTION_STATES and strength >= 60:
        base = max(5.0, base - strength * 0.35)
    if b in BUYER_ABSORPTION_STATES and strength >= 60:
        base = min(100.0, base + strength * 0.15)
    if behaviour.result_score > 25:
        base = min(100.0, base + 10.0)
    elif behaviour.result_score < -25:
        base = max(0.0, base - 15.0)
    return _clamp(base)


def _behaviour_short(behaviour: BehaviourResult) -> float:
    b = behaviour.behaviour
    if b == BehaviourState.INITIATIVE_SELLING:
        base = 95.0
    elif b == BehaviourState.RESPONSIVE_SELLING:
        base = 75.0
    elif b in BUYER_ABSORPTION_STATES:
        base = 15.0
    elif b in SELLER_ABSORPTION_STATES:
        base = 70.0
    elif b in INITIATIVE_LONG:
        base = 10.0
    else:
        base = 40.0
    strength = getattr(behaviour, "absorption_strength", 0.0) or 0.0
    if b in BUYER_ABSORPTION_STATES and strength >= 60:
        base = max(5.0, base - strength * 0.35)
    if b in SELLER_ABSORPTION_STATES and strength >= 60:
        base = min(100.0, base + strength * 0.15)
    if behaviour.result_score < -25:
        base = min(100.0, base + 10.0)
    elif behaviour.result_score > 25:
        base = max(0.0, base - 15.0)
    return _clamp(base)


def _liquidity_long(liquidity: LiquidityResult) -> float:
    nearest = liquidity.nearest_upside
    if nearest is None:
        return 50.0
    if nearest.distance_ticks <= 8:
        return 20.0
    if nearest.distance_ticks <= 40:
        return 70.0
    return 55.0


def _liquidity_short(liquidity: LiquidityResult) -> float:
    nearest = liquidity.nearest_downside
    if nearest is None:
        return 50.0
    if nearest.distance_ticks <= 8:
        return 20.0
    if nearest.distance_ticks <= 40:
        return 70.0
    return 55.0


def _rr_component(rr: RiskRewardResult) -> float:
    if _rr_ok(rr):
        return 100.0
    ratio = rr.plan.rr_ratio
    if ratio is not None and ratio >= 1.5:
        return 55.0
    return 15.0


def _weighted(components: dict[str, float]) -> float:
    total = sum(components[k] * WEIGHTS[k] for k in WEIGHTS)
    return _clamp(total)


def compute_long_score(
    auction: AuctionMapResult,
    structure: MarketStructureResult,
    orderflow: OrderFlowMetrics,
    behaviour: BehaviourResult,
    liquidity: LiquidityResult,
    rr_long: RiskRewardResult,
    reversal: ReversalContinuationResult | None = None,
) -> tuple[float, dict[str, float]]:
    del rr_long
    components = {
        "behaviour": _behaviour_long(behaviour),
        "orderflow": _orderflow_long(orderflow),
        "acceptance": _acceptance_long(behaviour, auction),
        "htf": _structure_long(structure),
        "liquidity": _liquidity_long(liquidity),
        "probability": _probability_long(reversal),
    }
    return _weighted(components), components


def compute_short_score(
    auction: AuctionMapResult,
    structure: MarketStructureResult,
    orderflow: OrderFlowMetrics,
    behaviour: BehaviourResult,
    liquidity: LiquidityResult,
    rr_short: RiskRewardResult,
    reversal: ReversalContinuationResult | None = None,
) -> tuple[float, dict[str, float]]:
    del rr_short
    components = {
        "behaviour": _behaviour_short(behaviour),
        "orderflow": _orderflow_short(orderflow),
        "acceptance": _acceptance_short(behaviour, auction),
        "htf": _structure_short(structure),
        "liquidity": _liquidity_short(liquidity),
        "probability": _probability_short(reversal),
    }
    return _weighted(components), components


def compute_wait_score(
    long_score: float,
    short_score: float,
    auction: AuctionMapResult,
    orderflow: OrderFlowMetrics,
    behaviour: BehaviourResult,
    liquidity: LiquidityResult,
    rr_long: RiskRewardResult,
    rr_short: RiskRewardResult,
    conflict: ConflictResult | None = None,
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
    if gap < SCORE_MARGIN:
        score += 12.0

    if not _rr_ok(rr_long) and not _rr_ok(rr_short):
        score += 18.0

    blockers = (long_blockers or []) + (short_blockers or [])
    score += min(22.0, 6.0 * len(blockers))

    if conflict:
        if conflict.level == "HIGH":
            score += 22.0
        elif conflict.level == "MEDIUM":
            score += 12.0

    if behaviour.acceptance in (
        AcceptanceState.FAILED_AUCTION,
        AcceptanceState.REJECTED_BREAKOUT,
    ):
        score += 8.0

    for nearest in (liquidity.nearest_upside, liquidity.nearest_downside):
        if nearest and nearest.distance_ticks <= 8:
            score += 6.0
            break

    if auction.vwap_position is None:
        score += 6.0

    return _clamp(score)


def compute_trade_scores(
    auction: AuctionMapResult,
    structure: MarketStructureResult,
    orderflow: OrderFlowMetrics,
    behaviour: BehaviourResult,
    liquidity: LiquidityResult,
    rr_long: RiskRewardResult,
    rr_short: RiskRewardResult,
    conflict: ConflictResult | None = None,
    reversal: ReversalContinuationResult | None = None,
    *,
    long_blockers: list[str] | None = None,
    short_blockers: list[str] | None = None,
) -> TradeScores:
    long_score, long_c = compute_long_score(
        auction, structure, orderflow, behaviour, liquidity, rr_long, reversal
    )
    short_score, short_c = compute_short_score(
        auction, structure, orderflow, behaviour, liquidity, rr_short, reversal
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
        conflict,
        long_blockers=long_blockers,
        short_blockers=short_blockers,
    )
    return TradeScores(
        long_score=round(long_score, 1),
        short_score=round(short_score, 1),
        wait_score=round(wait, 1),
        long_components=long_c,
        short_components=short_c,
    )
