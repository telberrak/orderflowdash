"""Behaviour / Effort vs Result panel."""

from __future__ import annotations

from orderflowdash.data.market_state import BehaviourState, MarketSnapshot
from orderflowdash.engines.absorption_exhaustion_engine import BehaviourResult
from orderflowdash.ui import format as F

SEGMENTS = 10


def _seg_bar(pct: float, fill_cls: str) -> str:
    filled = max(0, min(SEGMENTS, round(pct / (100 / SEGMENTS))))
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


def _status_row(label: str, value: str, *, label_cls: str = "", value_cls: str = "bull") -> str:
    lbl_cls = f" {label_cls}" if label_cls else ""
    return (
        f'<div class="beh-status-row">'
        f'<span class="beh-status-lbl{lbl_cls}">{F.esc(label)}</span>'
        f'<span class="beh-status-val {value_cls}">{F.esc(value)}</span>'
        f"</div>"
    )


def _effort_label(snapshot: MarketSnapshot) -> str:
    if snapshot.delta < 0:
        return "SELLER EFFORT"
    return "BUYER EFFORT"


def _behaviour_cls(state: BehaviourState) -> str:
    if state in (
        BehaviourState.INITIATIVE_BUYING,
        BehaviourState.RESPONSIVE_BUYING,
        BehaviourState.BUYER_ABSORPTION,
    ):
        return "bull"
    if state in (
        BehaviourState.INITIATIVE_SELLING,
        BehaviourState.RESPONSIVE_SELLING,
        BehaviourState.SELLER_ABSORPTION,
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


def _exhaustion(behaviour: BehaviourResult) -> tuple[str, str]:
    if behaviour.behaviour in (
        BehaviourState.BUYER_EXHAUSTION,
        BehaviourState.SELLER_EXHAUSTION,
    ):
        if behaviour.effort >= 0.65:
            return "HIGH", "bear"
        return "MEDIUM", "amber"
    if behaviour.effort >= 0.60 and behaviour.result <= 0.15:
        return "MEDIUM", "amber"
    return "LOW", "bull"


def _effort_quality(behaviour: BehaviourResult) -> tuple[str, str]:
    if behaviour.effort < 0.20:
        return "WEAK", "neutral"
    if behaviour.effort >= 0.50 and behaviour.result <= 0.25:
        return "POOR", "bear"
    if behaviour.result >= 0.55 and behaviour.effort >= 0.45:
        return "GOOD", "bull"
    if behaviour.result >= 0.35 and behaviour.effort >= 0.30:
        return "FAIR", "amber"
    return "FAIR", "amber"


def _participation(behaviour: BehaviourResult, snapshot: MarketSnapshot) -> tuple[str, str]:
    if snapshot.trade_count >= 1000 or behaviour.effort >= 0.45:
        return "ACTIVE", "bull"
    if snapshot.trade_count >= 250 or behaviour.effort >= 0.25:
        return "MODERATE", "amber"
    return "LOW", "neutral"


def render_behaviour_panel(behaviour: BehaviourResult, snapshot: MarketSnapshot) -> str:
    effort_pct = max(0.0, min(100.0, behaviour.effort * 100))
    result_pct = max(0.0, min(100.0, behaviour.result * 100))

    behaviour_label = behaviour.behaviour.value.upper()
    behaviour_cls = _behaviour_cls(behaviour.behaviour)

    init_buy = _initiative_status(
        behaviour,
        BehaviourState.INITIATIVE_BUYING,
        "INITIATIVE BUYING",
        label_cls="bull",
    )
    init_sell = _initiative_status(
        behaviour,
        BehaviourState.INITIATIVE_SELLING,
        "INITIATIVE SELLING",
        label_cls="bear",
    )
    exhaust_val, exhaust_cls = _exhaustion(behaviour)
    quality_val, quality_cls = _effort_quality(behaviour)
    part_val, part_cls = _participation(behaviour, snapshot)

    top = (
        _effort_bar_row(_effort_label(snapshot), effort_pct, "seg-bull")
        + _effort_bar_row("PRICE RESULT", result_pct, "seg-cyan")
    )

    bottom = (
        '<div class="beh-section-title">CURRENT BEHAVIOUR</div>'
        + _status_row("BEHAVIOUR", behaviour_label, value_cls=behaviour_cls)
        + _status_row(init_buy[0], init_buy[1], label_cls=init_buy[2], value_cls=init_buy[2])
        + _status_row(init_sell[0], init_sell[1], label_cls=init_sell[2], value_cls=init_sell[2])
        + _status_row("EXHAUSTION", exhaust_val, value_cls=exhaust_cls)
        + _status_row("EFFORT QUALITY", quality_val, value_cls=quality_cls)
        + _status_row("PARTICIPATION", part_val, value_cls=part_cls)
    )

    return (
        '<div class="beh-panel">'
        f'<div class="beh-top">{top}</div>'
        '<div class="beh-divider"></div>'
        f'<div class="beh-bottom">{bottom}</div>'
        "</div>"
    )
