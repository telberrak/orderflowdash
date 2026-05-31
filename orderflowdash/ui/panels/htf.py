"""HTF Bias panel — multi-timeframe trend table + bias score."""

from __future__ import annotations

from orderflowdash.data.market_state import Bias
from orderflowdash.engines.market_structure_engine import MarketStructureResult, TimeframeBias
from orderflowdash.ui import format as F

TF_DISPLAY = {
    "Daily": "DAILY",
    "4H": "4H",
    "1H": "1H",
    "15m": "15M",
    "5m": "5M",
}

MISSING = "N/A"


def _trend_arrow(bias: Bias) -> str:
    if bias == Bias.BULLISH:
        return "↑"
    if bias == Bias.BEARISH:
        return "↓"
    if bias in (Bias.PULLBACK, Bias.BALANCE):
        return "→"
    return "—"


def _bias_cls(bias: Bias) -> str:
    if bias == Bias.BULLISH:
        return "bull"
    if bias == Bias.BEARISH:
        return "bear"
    if bias in (Bias.PULLBACK, Bias.BALANCE):
        return "amber"
    return "neutral"


def _score_display(bias_score: float | None) -> tuple[str, str]:
    """Map 0–100 engine score to X/50 display."""
    if bias_score is None:
        return MISSING, "neutral"
    value = int(round(bias_score / 2))
    value = max(0, min(50, value))
    if value >= 30:
        cls = "bull"
    elif value <= 20:
        cls = "bear"
    else:
        cls = "score-warn"
    return f"{value}/50", cls


def _row_html(row: TimeframeBias) -> str:
    label = TF_DISPLAY.get(row.timeframe, row.timeframe.upper())
    if not row.data_available:
        return (
            f'<div class="htf-row">'
            f"<span>{F.esc(label)}</span>"
            f'<span class="htf-trend neutral">{MISSING}</span>'
            f'<span class="htf-bias neutral">{MISSING}</span>'
            f"</div>"
        )
    cls = _bias_cls(row.bias)
    arrow = _trend_arrow(row.bias)
    bias_txt = row.bias.value.upper()
    return (
        f'<div class="htf-row">'
        f"<span>{F.esc(label)}</span>"
        f'<span class="htf-trend {cls}">{F.esc(arrow)}</span>'
        f'<span class="htf-bias {cls}">{F.esc(bias_txt)}</span>'
        f"</div>"
    )


def render_htf_panel(structure: MarketStructureResult) -> str:
    rows = "".join(_row_html(row) for row in structure.timeframe_biases)
    score_txt, score_cls = _score_display(structure.bias_score)

    return (
        '<div class="htf-panel">'
        '<div class="htf-table">'
        '<div class="htf-head">'
        "<span>TIMEFRAME</span><span>TREND</span><span>BIAS</span>"
        "</div>"
        f"{rows}"
        "</div>"
        '<div class="htf-footer">'
        '<span class="htf-score-lbl">BIAS SCORE</span>'
        f'<span class="htf-score-val {score_cls}">{F.esc(score_txt)}</span>'
        "</div>"
        "</div>"
    )
