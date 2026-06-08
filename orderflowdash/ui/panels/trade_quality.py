"""Trade Quality Score panel — composite setup quality breakdown."""

from __future__ import annotations

from orderflowdash.data.market_state import (
    BehaviourState,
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
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.engines.market_structure_engine import MarketStructureResult
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.engines.pipeline import AnalysisBundle
from orderflowdash.engines.risk_reward_engine import RiskRewardResult
from orderflowdash.models.trade_decision import Decision, TradeDecision
from orderflowdash.ui import format as F

SEGMENTS = 10
SCORE_KEYS = ("LOCATION", "CONTROL", "BEHAVIOUR", "LIQUIDITY", "RISK / REWARD")


def total_score_from_components(
    location: int,
    control: int,
    behaviour: int,
    liquidity: int,
    risk_reward: int,
) -> int:
    """Total = sum of displayed /10 component scores × 2 (max 100)."""
    return min(
        100,
        (location + control + behaviour + liquidity + risk_reward) * 2,
    )

_INITIATIVE_LONG = {BehaviourState.INITIATIVE_BUYING, BehaviourState.RESPONSIVE_BUYING}
_INITIATIVE_SHORT = {BehaviourState.INITIATIVE_SELLING, BehaviourState.RESPONSIVE_SELLING}
_ABSORPTION = BUYER_ABSORPTION_STATES | SELLER_ABSORPTION_STATES


def _to_ten(raw: float, maximum: float) -> int:
    if maximum <= 0:
        return 0
    return max(0, min(10, int(round(raw / maximum * 10))))


def _location_score(
    auction: AuctionMapResult,
    structure: MarketStructureResult,
    *,
    long: bool,
) -> int:
    bias = structure.bias_score if structure.bias_score is not None else 50.0
    pts = 0.0
    if long:
        if bias >= 55:
            pts += min(20.0, (bias - 50) * 0.4)
        if auction.value_position == ValuePosition.ABOVE_VALUE:
            pts += 12.0
        elif auction.value_position == ValuePosition.INSIDE_VALUE:
            pts += 6.0
        if auction.vwap_position == VwapPosition.ABOVE_VWAP:
            pts += 10.0
    else:
        if bias <= 45:
            pts += min(20.0, (50 - bias) * 0.4)
        if auction.value_position == ValuePosition.BELOW_VALUE:
            pts += 12.0
        elif auction.value_position == ValuePosition.INSIDE_VALUE:
            pts += 6.0
        if auction.vwap_position == VwapPosition.BELOW_VWAP:
            pts += 10.0
    return _to_ten(pts, 42.0)


def _control_score(orderflow: OrderFlowMetrics, *, long: bool) -> int:
    state = orderflow.control_state
    if long:
        if state == ControlState.STRONG_BUYERS:
            pts = 15.0
        elif state == ControlState.WEAK_BUYERS:
            pts = 8.0
        elif state == ControlState.NEUTRAL:
            pts = 4.0
        else:
            pts = 0.0
    else:
        if state == ControlState.STRONG_SELLERS:
            pts = 15.0
        elif state == ControlState.WEAK_SELLERS:
            pts = 8.0
        elif state == ControlState.NEUTRAL:
            pts = 4.0
        else:
            pts = 0.0
    return _to_ten(pts, 15.0)


def _behaviour_score(behaviour: BehaviourResult, *, long: bool) -> int:
    pts = 0.0
    initiative = _INITIATIVE_LONG if long else _INITIATIVE_SHORT
    if behaviour.behaviour in initiative:
        pts += 15.0
    if behaviour.behaviour not in _ABSORPTION:
        pts += 10.0
    return _to_ten(pts, 25.0)


def _liquidity_score(liquidity: LiquidityResult, *, long: bool) -> int:
    nearest = liquidity.nearest_upside if long else liquidity.nearest_downside
    if nearest is None:
        return 3
    ticks = nearest.distance_ticks
    if ticks <= 15:
        return 10
    if ticks <= 40:
        return 8
    if ticks <= 80:
        return 5
    return 3


def _rr_score(rr: RiskRewardResult) -> int:
    if rr.valid:
        ratio = rr.plan.rr_ratio or 2.0
        if ratio >= 3.0:
            return 10
        if ratio >= 2.5:
            return 9
        return 8
    ratio = rr.plan.rr_ratio
    if ratio is not None and ratio >= 1.5:
        return 5
    return 2


def _direction(decision: TradeDecision) -> bool:
    if decision.decision == Decision.LONG:
        return True
    if decision.decision == Decision.SHORT:
        return False
    return decision.long_score >= decision.short_score


def compute_quality_scores(bundle: AnalysisBundle) -> tuple[dict[str, int], int]:
    long = _direction(bundle.decision)
    rr = bundle.rr_long if long else bundle.rr_short

    location = _location_score(bundle.auction, bundle.structure, long=long)
    control = _control_score(bundle.orderflow, long=long)
    behaviour = _behaviour_score(bundle.behaviour, long=long)
    liquidity = _liquidity_score(bundle.liquidity, long=long)
    risk_reward = _rr_score(rr)

    scores = {
        "LOCATION": location,
        "CONTROL": control,
        "BEHAVIOUR": behaviour,
        "LIQUIDITY": liquidity,
        "RISK / REWARD": risk_reward,
    }
    total = total_score_from_components(location, control, behaviour, liquidity, risk_reward)
    return scores, total


def _seg_bar(score: int) -> str:
    filled = max(0, min(SEGMENTS, score))
    blocks = []
    for i in range(SEGMENTS):
        cls = "seg-bull" if i < filled else "seg-empty"
        blocks.append(f'<span class="seg-block {cls}"></span>')
    return f'<span class="seg-bar">{"".join(blocks)}</span>'


def _metric_row(label: str, score: int) -> str:
    return (
        f'<div class="tq-row">'
        f"<span>{F.esc(label)}</span>"
        f'<span class="tq-bar-line">{_seg_bar(score)}</span>'
        f'<span class="tq-score">{score} / 10</span>'
        f"</div>"
    )


def render_trade_quality_panel(bundle: AnalysisBundle) -> str:
    scores, _ = compute_quality_scores(bundle)
    total = total_score_from_components(
        scores["LOCATION"],
        scores["CONTROL"],
        scores["BEHAVIOUR"],
        scores["LIQUIDITY"],
        scores["RISK / REWARD"],
    )
    rows = "".join(_metric_row(label, score) for label, score in scores.items())

    return (
        '<div class="tq-panel">'
        f'<div class="tq-metrics">{rows}</div>'
        '<div class="tq-footer">'
        '<span class="tq-total-lbl">TOTAL SCORE</span>'
        f'<span class="tq-total-val">{total} / 100</span>'
        "</div>"
        "</div>"
    )
