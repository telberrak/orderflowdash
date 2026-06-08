"""Behaviour / Effort vs Result panel."""

from __future__ import annotations

from orderflowdash.data.market_state import BehaviourState, MarketSnapshot
from orderflowdash.engines.absorption_exhaustion_engine import (
    BUYER_ABSORPTION_STATES,
    SELLER_ABSORPTION_STATES,
    BehaviourResult,
)
from orderflowdash.ui import format as F

SEGMENTS = 10


def _seg_bar(pct: float, fill_cls: str) -> str:
    filled = max(0, min(SEGMENTS, round(abs(pct) / (100 / SEGMENTS))))
    blocks = []
    for i in range(SEGMENTS):
        cls = fill_cls if i < filled else "seg-empty"
        blocks.append(f'<span class="seg-block {cls}"></span>')
    return f'<span class="seg-bar">{"".join(blocks)}</span>'


def _effort_bar_row(label: str, pct: float, fill_cls: str) -> str:
    return (
        f'<div class="beh-bar-row">'
        f"<span>{F.esc(label)}</span>"
        f'<span class="beh-bar-line">'
        f'<span class="beh-pct amber">{pct:.1f}%</span>'
        f"{_seg_bar(pct, fill_cls)}"
        f"</span>"
        f"</div>"
    )


def _result_bar_row(label: str, score: float) -> str:
    cls = "bull" if score > 5 else "bear" if score < -5 else "neutral"
    fill_cls = "seg-bull" if score > 0 else "seg-bear" if score < 0 else "seg-cyan"
    return (
        f'<div class="beh-bar-row">'
        f"<span>{F.esc(label)}</span>"
        f'<span class="beh-bar-line">'
        f'<span class="beh-pct {cls}">{score:+.0f}%</span>'
        f"{_seg_bar(score, fill_cls)}"
        f"</span>"
        f"</div>"
    )


def _status_row(label: str, value: str, *, label_cls: str = "", value_cls: str = "bull") -> str:
    lbl_cls = f" {label_cls}" if label_cls else ""
    return (
        f'<div class="beh-status-row">'
        f'<span class="beh-status-lbl{lbl_cls}">{F.esc(label)}</span>'
        f'<span class="beh-status-val {value_cls}">{F.esc(value)}</span>'
        f"</div>"
    )


def _effort_label(behaviour: BehaviourResult) -> str:
    if behaviour.dominant_side == "sellers":
        return "SELLER EFFORT"
    if behaviour.dominant_side == "buyers":
        return "BUYER EFFORT"
    return "MARKET EFFORT"


def _behaviour_cls(state: BehaviourState) -> str:
    if state in (
        BehaviourState.INITIATIVE_BUYING,
        BehaviourState.RESPONSIVE_BUYING,
        BehaviourState.BUYER_ABSORPTION,
        BehaviourState.STRONG_BUYER_ABSORPTION,
    ):
        return "bull"
    if state in (
        BehaviourState.INITIATIVE_SELLING,
        BehaviourState.RESPONSIVE_SELLING,
        BehaviourState.SELLER_ABSORPTION,
        BehaviourState.STRONG_SELLER_ABSORPTION,
    ):
        return "bear"
    if state in (BehaviourState.BUYER_EXHAUSTION, BehaviourState.SELLER_EXHAUSTION):
        return "amber"
    return "neutral"


def _initiative_status(
    behaviour: BehaviourResult,
    state: BehaviourState,
    label: str,
    *,
    label_cls: str,
) -> tuple[str, str, str]:
    if behaviour.behaviour == state:
        return label, "ACTIVE", label_cls
    return label, "NONE", label_cls


def _absorption_status(behaviour: BehaviourResult, side: str) -> tuple[str, str, str]:
    label = f"{side.upper()} ABSORPTION"
    if side == "buyer" and behaviour.behaviour in BUYER_ABSORPTION_STATES:
        return label, "ACTIVE", "bull"
    if side == "seller" and behaviour.behaviour in SELLER_ABSORPTION_STATES:
        return label, "ACTIVE", "bear"
    return label, "NONE", "neutral"


def _exhaustion(behaviour: BehaviourResult) -> tuple[str, str]:
    if behaviour.behaviour in (
        BehaviourState.BUYER_EXHAUSTION,
        BehaviourState.SELLER_EXHAUSTION,
    ):
        return "HIGH", "bear"
    if behaviour.effort >= 0.65 and abs(behaviour.result_score) < 15:
        return "MEDIUM", "amber"
    return "LOW", "bull"


def render_behaviour_panel(behaviour: BehaviourResult, snapshot: MarketSnapshot) -> str:
    del snapshot
    effort_pct = max(0.0, min(100.0, behaviour.effort * 100))
    behaviour_label = behaviour.behaviour.value.upper()
    behaviour_cls = _behaviour_cls(behaviour.behaviour)

    init_buy = _initiative_status(
        behaviour, BehaviourState.INITIATIVE_BUYING, "INITIATIVE BUYING", label_cls="bull"
    )
    init_sell = _initiative_status(
        behaviour, BehaviourState.INITIATIVE_SELLING, "INITIATIVE SELLING", label_cls="bear"
    )
    resp_buy = _initiative_status(
        behaviour, BehaviourState.RESPONSIVE_BUYING, "RESPONSIVE BUYING", label_cls="bull"
    )
    resp_sell = _initiative_status(
        behaviour, BehaviourState.RESPONSIVE_SELLING, "RESPONSIVE SELLING", label_cls="bear"
    )
    buy_abs = _absorption_status(behaviour, "buyer")
    sell_abs = _absorption_status(behaviour, "seller")
    exhaust_val, exhaust_cls = _exhaustion(behaviour)

    top = _effort_bar_row(_effort_label(behaviour), effort_pct, "seg-bull") + _result_bar_row(
        "PRICE RESULT", behaviour.result_score
    )

    bottom = (
        '<div class="beh-section-title">CURRENT BEHAVIOUR</div>'
        + _status_row("BEHAVIOUR", behaviour_label, value_cls=behaviour_cls)
        + (
            _status_row("SESSION PHASE", behaviour.session_phase, value_cls="amber")
            if behaviour.session_phase != "UNCLEAR"
            else ""
        )
        + (
            _status_row("ABSORPTION", behaviour.absorption.upper(), value_cls="amber")
            if behaviour.absorption != "None"
            else ""
        )
        + (
            _status_row(
                "ABSORPTION STRENGTH",
                f"{behaviour.absorption_strength:.0f}/100 ({behaviour.absorption_confidence})",
                value_cls="amber",
            )
            if behaviour.absorption_strength > 0
            else ""
        )
        + _status_row(init_buy[0], init_buy[1], label_cls=init_buy[2], value_cls=init_buy[2])
        + _status_row(init_sell[0], init_sell[1], label_cls=init_sell[2], value_cls=init_sell[2])
        + _status_row(resp_buy[0], resp_buy[1], label_cls=resp_buy[2], value_cls=resp_buy[2])
        + _status_row(resp_sell[0], resp_sell[1], label_cls=resp_sell[2], value_cls=resp_sell[2])
        + _status_row(buy_abs[0], buy_abs[1], label_cls=buy_abs[2], value_cls=buy_abs[2])
        + _status_row(sell_abs[0], sell_abs[1], label_cls=sell_abs[2], value_cls=sell_abs[2])
        + _status_row("EXHAUSTION", exhaust_val, value_cls=exhaust_cls)
        + _status_row("RESULT QUALITY", behaviour.result_quality.upper(), value_cls=behaviour_cls)
    )

    return (
        '<div class="beh-panel">'
        f'<div class="beh-top">{top}</div>'
        '<div class="beh-divider"></div>'
        f'<div class="beh-bottom">{bottom}</div>'
        "</div>"
    )
