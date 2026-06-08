"""Final Decision panel — market bias, trade state, readiness, blockers."""

from __future__ import annotations

from orderflowdash.engines.pipeline import AnalysisBundle
from orderflowdash.models.instrument_metadata import InstrumentMetadata
from orderflowdash.models.trade_decision import (
    ChecklistItem,
    MarketBias,
    TradeDecision,
    TradeState,
)
from orderflowdash.data.market_state import MarketSnapshot
from orderflowdash.ui import format as F

MAX_BULLETS = 6


def _bias_cls(bias: MarketBias) -> str:
    if bias in (MarketBias.STRONG_BULLISH, MarketBias.BULLISH):
        return "bull"
    if bias in (MarketBias.STRONG_BEARISH, MarketBias.BEARISH):
        return "bear"
    return "neutral"


def _state_cls(state: TradeState) -> str:
    if state in (TradeState.LONG_ACTIVE, TradeState.LONG_SETUP_FORMING):
        return "bull"
    if state in (TradeState.SHORT_ACTIVE, TradeState.SHORT_SETUP_FORMING):
        return "bear"
    if "WAIT FOR" in state.value:
        return "amber"
    return "neutral"


def _icon(met: bool) -> str:
    return "✓" if met else "·"


def _bullet(text: str, *, warn: bool = False) -> str:
    cls = "warn" if warn else "info"
    icon = "[!]" if warn else "✓"
    return (
        f'<div class="fd-bullet fd-{cls}">'
        f'<span class="fd-icon">{F.esc(icon)}</span>'
        f'<span class="fd-text">{F.esc(text)}</span>'
        f"</div>"
    )


def _checklist(title: str, items: list[ChecklistItem]) -> str:
    if not items:
        return ""
    rows = "".join(
        _bullet(
            item.label if item.met else f"{item.label} (pending)",
            warn=not item.met,
        )
        for item in items[:6]
    )
    return f'<div class="fd-section-hdr">{F.esc(title)}</div>{rows}'


def render_decision_panel(
    bundle: AnalysisBundle,
    snapshot: MarketSnapshot,
    meta: InstrumentMetadata,
) -> str:
    del snapshot, meta
    d = bundle.decision
    bias_cls = _bias_cls(d.market_bias)
    state_cls = _state_cls(d.trade_state)
    readiness = d.trade_readiness

    blockers_html = ""
    if d.major_blockers:
        for b in d.major_blockers[:4]:
            blockers_html += _bullet(b, warn=True)
    else:
        blockers_html = _bullet("None", warn=False)

    missing_html = "".join(_bullet(line.replace("Missing: ", ""), warn=True) for line in d.rejection_detail[:4])

    right = (
        _checklist("TO BECOME LONG", d.to_become_long)
        + _checklist("TO BECOME SHORT", d.to_become_short)
        + '<div class="fd-section-hdr">MAJOR BLOCKERS</div>'
        + blockers_html
    )
    if missing_html:
        right = f'<div class="fd-section-hdr">MISSING</div>{missing_html}' + right

    return (
        '<div class="fd-panel">'
        '<div class="fd-left">'
        '<div class="fd-conf-lbl">MARKET BIAS</div>'
        f'<div class="fd-verdict {bias_cls}" style="font-size:calc(0.78rem * var(--panel-inner-scale))">'
        f"{F.esc(d.market_bias.value)}</div>"
        '<div class="fd-conf-lbl">TRADE STATE</div>'
        f'<div class="fd-verdict {state_cls}" style="font-size:calc(0.78rem * var(--panel-inner-scale))">'
        f"{F.esc(d.trade_state.value)}</div>"
        '<div class="fd-conf-lbl">CONFIDENCE</div>'
        f'<div class="fd-conf-val">{int(round(d.confidence))}%</div>'
        '<div class="fd-readiness">'
        f'<span class="fd-conf-lbl">READINESS </span>'
        f'<span class="fd-conf-val">{int(round(readiness.score))}/100</span>'
        f' <span class="fd-conf-lbl">({F.esc(readiness.label)})</span>'
        "</div>"
        "</div>"
        '<div class="fd-divider"></div>'
        f'<div class="fd-right">{right}</div>'
        "</div>"
    )
