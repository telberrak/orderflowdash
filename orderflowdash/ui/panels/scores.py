"""Scores panel — long / short / wait scores and edge."""

from __future__ import annotations

from orderflowdash.models.trade_decision import Decision, TradeDecision
from orderflowdash.ui import format as F


def edge_label(decision: TradeDecision) -> tuple[str, str]:
    edge = decision.decision.value
    if decision.decision == Decision.LONG:
        return edge, "bull"
    if decision.decision == Decision.SHORT:
        return edge, "bear"
    return edge, "amber"


def _score_row(label: str, value: int, *, label_cls: str = "", value_cls: str = "neutral") -> str:
    lbl = f"scores-lbl {label_cls}".strip() if label_cls else "scores-lbl"
    return (
        f'<div class="scores-row">'
        f'<span class="{lbl}">{F.esc(label)}</span>'
        f'<span class="scores-val {value_cls}">{value} / 100</span>'
        f"</div>"
    )


def render_scores_panel(decision: TradeDecision) -> str:
    long_val = int(round(decision.long_score))
    short_val = int(round(decision.short_score))
    wait_val = int(round(decision.wait_score))
    edge, edge_cls = edge_label(decision)

    rows = (
        _score_row("LONG SCORE", long_val, value_cls="bull")
        + _score_row("SHORT SCORE", short_val, label_cls="bear", value_cls="bear")
        + _score_row("WAIT SCORE", wait_val, value_cls="amber")
    )

    return (
        '<div class="scores-panel">'
        f'<div class="scores-body">{rows}</div>'
        '<div class="scores-divider"></div>'
        '<div class="scores-edge">'
        '<span class="scores-lbl">EDGE</span>'
        f'<span class="scores-edge-val {edge_cls}">{F.esc(edge)}</span>'
        "</div>"
        "</div>"
    )
