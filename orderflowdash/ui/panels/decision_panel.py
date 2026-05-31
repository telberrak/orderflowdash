"""Final Decision panel — verdict, confidence, and reason bullets."""

from __future__ import annotations

from orderflowdash.engines.pipeline import AnalysisBundle
from orderflowdash.models.instrument_metadata import InstrumentMetadata
from orderflowdash.models.trade_decision import Decision, TradeDecision
from orderflowdash.data.market_state import MarketSnapshot
from orderflowdash.ui import format as F

MAX_BULLETS = 6


def _decision_cls(decision: Decision) -> str:
    if decision == Decision.LONG:
        return "bull"
    if decision == Decision.SHORT:
        return "bear"
    return "amber"


def _icon(kind: str) -> str:
    if kind == "warn":
        return "[!!]"
    if kind == "observe":
        return "⊘"
    return "✓"


def _bullet(text: str, kind: str) -> str:
    cls = "warn" if kind == "warn" else "observe" if kind == "observe" else "info"
    return (
        f'<div class="fd-bullet fd-{cls}">'
        f'<span class="fd-icon">{F.esc(_icon(kind))}</span>'
        f'<span class="fd-text">{F.esc(text)}</span>'
        f"</div>"
    )


def _confidence(decision: TradeDecision) -> int:
    if decision.decision == Decision.LONG:
        return int(round(decision.long_score))
    if decision.decision == Decision.SHORT:
        return int(round(decision.short_score))
    return int(round(max(decision.wait_score, decision.long_score, decision.short_score)))


def _all_bullets(decision: TradeDecision) -> list[tuple[str, str]]:
    bullets: list[tuple[str, str]] = []
    seen: set[str] = set()

    def add(text: str, kind: str) -> None:
        key = text.strip().lower()
        if not key or key in seen:
            return
        seen.add(key)
        bullets.append((text, kind))

    if decision.decision == Decision.WAIT:
        for reason in decision.reasons:
            add(reason, "warn")
    else:
        for reason in decision.reasons:
            add(reason, "info")
        for warning in decision.warnings:
            add(warning, "observe")

    return bullets[:MAX_BULLETS]


def render_decision_panel(
    bundle: AnalysisBundle,
    snapshot: MarketSnapshot,
    meta: InstrumentMetadata,
) -> str:
    del snapshot, meta
    decision = bundle.decision
    verdict = decision.decision.value
    cls = _decision_cls(decision.decision)
    confidence = _confidence(decision)

    bullets = "".join(_bullet(text, kind) for text, kind in _all_bullets(decision))
    if not bullets:
        bullets = _bullet("Awaiting sufficient market context", "observe")

    return (
        '<div class="fd-panel">'
        f'<div class="fd-left">'
        f'<div class="fd-verdict {cls}">{F.esc(verdict)}</div>'
        f'<div class="fd-conf-lbl">CONFIDENCE</div>'
        f'<div class="fd-conf-val">{confidence}%</div>'
        f"</div>"
        f'<div class="fd-divider"></div>'
        f'<div class="fd-right">{bullets}</div>'
        "</div>"
    )
