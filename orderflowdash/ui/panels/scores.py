"""Scores panel — long / short scores, edge bands, trade state."""

from __future__ import annotations

from orderflowdash.models.trade_decision import MarketBias, TradeDecision, TradeState
from orderflowdash.ui import format as F


def _band_cls(band: str) -> str:
    if band in ("STRONG", "TRADEABLE"):
        return "bull"
    if band in ("WEAK", "NO EDGE"):
        return "bear"
    return "amber"


def _state_cls(state: TradeState) -> str:
    if state in (TradeState.LONG_ACTIVE, TradeState.LONG_SETUP_FORMING):
        return "bull"
    if state in (TradeState.SHORT_ACTIVE, TradeState.SHORT_SETUP_FORMING):
        return "bear"
    return "amber"


def _score_row(label: str, value: int, *, value_cls: str = "neutral") -> str:
    return (
        f'<div class="scores-row">'
        f'<span class="scores-lbl">{F.esc(label)}</span>'
        f'<span class="scores-val {value_cls}">{value} / 100</span>'
        f"</div>"
    )


def _band_row(label: str, band: str) -> str:
    return (
        f'<div class="scores-row">'
        f'<span class="scores-lbl">{F.esc(label)}</span>'
        f'<span class="scores-val {_band_cls(band)}">{F.esc(band)}</span>'
        f"</div>"
    )


def render_scores_panel(decision: TradeDecision) -> str:
    long_val = int(round(decision.long_score))
    short_val = int(round(decision.short_score))
    ready = int(round(decision.trade_readiness.score))
    bias_cls = "bull" if decision.market_bias in (MarketBias.BULLISH, MarketBias.STRONG_BULLISH) else (
        "bear" if decision.market_bias in (MarketBias.BEARISH, MarketBias.STRONG_BEARISH) else "neutral"
    )

    rows = (
        _score_row("LONG SCORE", long_val, value_cls="bull")
        + _score_row("SHORT SCORE", short_val, value_cls="bear")
        + _band_row("LONG EDGE", decision.long_edge_band.upper())
        + _band_row("SHORT EDGE", decision.short_edge_band.upper())
        + _score_row("TRADE READINESS", ready, value_cls="amber")
    )

    return (
        '<div class="scores-panel">'
        f'<div class="scores-body">{rows}</div>'
        '<div class="scores-divider"></div>'
        '<div class="scores-edge">'
        '<span class="scores-lbl">BIAS</span>'
        f'<span class="scores-edge-val {bias_cls}">{F.esc(decision.market_bias.value)}</span>'
        '<span class="scores-lbl" style="margin-left:0.35rem">STATE</span>'
        f'<span class="scores-edge-val {_state_cls(decision.trade_state)}">'
        f"{F.esc(decision.trade_state.value)}</span>"
        "</div>"
        "</div>"
    )
