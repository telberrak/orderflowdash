"""Reversal & Continuation Probability panel renderer."""

from __future__ import annotations

from orderflowdash.engines.reversal_continuation_engine import (
    BIAS_LABELS,
    ReversalContinuationResult,
    SignalState,
    TimeframeProbability,
)
from orderflowdash.ui import format as F

BAR_SEGMENTS = 20
STRENGTH_SEGMENTS = 10


def _tone_cls(key: str) -> str:
    return {
        "bear_rev": "rcp-bear-rev",
        "bull_rev": "rcp-bull-rev",
        "bear_cont": "rcp-bear-cont",
        "bull_cont": "rcp-bull-cont",
    }.get(key, "rcp-neutral")


def _bar_html(label: str, pct: int, tone: str) -> str:
    filled = max(0, min(BAR_SEGMENTS, round(pct / (100 / BAR_SEGMENTS))))
    blocks = []
    for i in range(BAR_SEGMENTS):
        cls = tone if i < filled else "rcp-bar-empty"
        blocks.append(f'<span class="rcp-bar-seg {cls}"></span>')
    return (
        f'<div class="rcp-prob-row">'
        f'<span class="rcp-prob-lbl">{F.esc(label)}</span>'
        f'<span class="rcp-prob-track"><span class="rcp-prob-bar">{"".join(blocks)}</span></span>'
        f'<span class="rcp-prob-pct {tone}">{pct}%</span>'
        f"</div>"
    )


def _strength_blocks(pct: int, tone: str) -> str:
    filled = max(0, min(STRENGTH_SEGMENTS, round(pct / (100 / STRENGTH_SEGMENTS))))
    return "".join(
        f'<span class="rcp-str-seg {tone if i < filled else "rcp-str-empty"}"></span>'
        for i in range(STRENGTH_SEGMENTS)
    )


def _score_bar(score: int, tone: str) -> str:
    filled = max(0, min(10, round(score / 10)))
    return "".join(
        f'<span class="rcp-sc-seg {tone if i < filled else "rcp-sc-empty"}"></span>'
        for i in range(10)
    )


def _badge(text: str, severe: bool) -> str:
    cls = "rcp-badge-severe" if severe else "rcp-badge"
    return f'<span class="{cls}">{F.esc(text)}</span>'


def _signal_row(sig: SignalState) -> str:
    icon = "✓" if sig.active else "✗"
    icon_cls = "rcp-sig-on" if sig.active else "rcp-sig-off"
    tone = sig.tone if sig.active else "neutral"
    return (
        f'<div class="rcp-sig-row">'
        f'<span class="rcp-sig-icon {icon_cls}">{icon}</span>'
        f'<span class="rcp-sig-name">{F.esc(sig.label)}</span>'
        f'<span class="rcp-sig-mean rcp-tone-{tone}">{F.esc(sig.interpretation)}</span>'
        f"</div>"
    )


def _tf_row(row: TimeframeProbability) -> str:
    sel = " rcp-tf-selected" if row.selected else ""
    bias_cls = _tone_cls(row.bias_key)
    return (
        f'<div class="rcp-tf-row{sel}">'
        f'<span>{F.esc(row.timeframe.upper())}</span>'
        f"<span>{row.bull_rev}%</span>"
        f"<span>{row.bear_rev}%</span>"
        f"<span>{row.bull_cont}%</span>"
        f"<span>{row.bear_cont}%</span>"
        f'<span class="{bias_cls}">{F.esc(BIAS_LABELS[row.bias_key])}</span>'
        f"</div>"
    )


def render_reversal_panel(result: ReversalContinuationResult) -> str:
    tone = _tone_cls(result.primary_key)
    probs = [
        ("BEARISH REVERSAL", result.bearish_reversal, "rcp-bear-rev"),
        ("BULLISH REVERSAL", result.bullish_reversal, "rcp-bull-rev"),
        ("BEARISH CONTINUATION", result.bearish_continuation, "rcp-bear-cont"),
        ("BULLISH CONTINUATION", result.bullish_continuation, "rcp-bull-cont"),
    ]
    bars = "".join(_bar_html(lbl, pct, cls) for lbl, pct, cls in probs)

    reasons = "".join(f"<li>{F.esc(r)}</li>" for r in result.reasons)
    signals = "".join(_signal_row(s) for s in result.signals)
    tf_rows = "".join(_tf_row(r) for r in result.timeframe_results)

    pdc_sign = "+" if result.distance_from_pdc_pct >= 0 else ""
    vwap_sign = "+" if result.distance_from_vwap_sd >= 0 else ""
    pdc_severe = result.pdc_badge in ("EXTREME", "EXHAUSTED")
    vwap_severe = result.vwap_badge in ("EXTREME", "EXHAUSTED")
    em_severe = result.em_badge in ("EXHAUSTED", "EXTENDED")

    conf_text = f"{result.confidence_label} ({result.confidence_pct}%)"
    cons_key = result.primary_key
    for key, label in {
        "bear_rev": "BEARISH REVERSAL",
        "bull_rev": "BULLISH REVERSAL",
        "bear_cont": "BEARISH CONTINUATION",
        "bull_cont": "BULLISH CONTINUATION",
    }.items():
        if label == result.consensus_bias:
            cons_key = key
            break
    consensus_cls = _tone_cls(cons_key)

    stretch_tone = "rcp-bear-rev" if result.distance_from_pdc_pct >= 0 else "rcp-bull-rev"

    return (
        '<div class="rcp-panel">'
        '<div class="rcp-row rcp-row-1">'
        f'<div class="rcp-bars">{bars}</div>'
        '<div class="rcp-card rcp-bias-card">'
        '<div class="rcp-card-title">PRIMARY BIAS</div>'
        f'<div class="rcp-primary {tone}">{F.esc(result.primary_bias)}</div>'
        '<div class="rcp-card-title">CONFIDENCE</div>'
        f'<div class="rcp-conf {tone}">{F.esc(conf_text)}</div>'
        '<div class="rcp-card-title">STRENGTH</div>'
        f'<div class="rcp-strength">{_strength_blocks(result.confidence_pct, tone)}</div>'
        "</div>"
        '<div class="rcp-card rcp-reasons-card">'
        '<div class="rcp-card-title">TOP REASONS</div>'
        f'<ul class="rcp-reasons {tone}">{reasons}</ul>'
        "</div>"
        "</div>"
        '<div class="rcp-row rcp-row-2">'
        '<div class="rcp-card rcp-levels-card">'
        '<div class="rcp-card-title">DISTANCE FROM LEVELS</div>'
        f'<div class="rcp-level-row"><span>FROM PDC</span>'
        f'<span class="rcp-level-val {tone}">{pdc_sign}{result.distance_from_pdc_pct:.2f}%</span>'
        f"{_badge(result.pdc_badge, pdc_severe)}</div>"
        f'<div class="rcp-level-row"><span>FROM VWAP</span>'
        f'<span class="rcp-level-val {tone}">{vwap_sign}{abs(result.distance_from_vwap_sd):.2f} SD</span>'
        f"{_badge(result.vwap_badge, vwap_severe)}</div>"
        f'<div class="rcp-level-row"><span>EXPECTED MOVE UTILIZATION</span>'
        f'<span class="rcp-level-val {tone}">{result.expected_move_utilization:.0f}%</span>'
        f"{_badge(result.em_badge, em_severe)}</div>"
        "</div>"
        '<div class="rcp-card rcp-scores-card">'
        '<div class="rcp-card-title">SCORES</div>'
        f'<div class="rcp-score-row"><span>STRETCH SCORE</span>'
        f'<span class="rcp-score-val {stretch_tone}">{result.stretch_score} /100</span></div>'
        f'<div class="rcp-score-bar">{_score_bar(result.stretch_score, stretch_tone)}</div>'
        f'<div class="rcp-score-row"><span>CONFIRMATION SCORE</span>'
        f'<span class="rcp-score-val rcp-bear-cont">{result.confirmation_score} /100</span></div>'
        f'<div class="rcp-score-bar">{_score_bar(result.confirmation_score, "rcp-bear-cont")}</div>'
        "</div>"
        '<div class="rcp-card rcp-signals-card">'
        '<div class="rcp-card-title">SIGNALS</div>'
        f'<div class="rcp-signals">{signals}</div>'
        "</div>"
        "</div>"
        '<div class="rcp-row rcp-row-3">'
        '<div class="rcp-card rcp-tf-card">'
        '<div class="rcp-card-title">PROBABILITY BY TIMEFRAME</div>'
        '<div class="rcp-tf-head">'
        "<span>TF</span><span>BULL REV</span><span>BEAR REV</span>"
        "<span>BULL CONT</span><span>BEAR CONT</span><span>BIAS</span>"
        "</div>"
        f"{tf_rows}"
        f'<div class="rcp-tf-consensus">'
        f"<span>CONSENSUS (1m - 1H)</span>"
        f'<span class="{consensus_cls}">{F.esc(result.consensus_bias)}</span>'
        f'<span class="{consensus_cls}">{result.consensus_pct}%</span>'
        f"</div>"
        "</div>"
        '<div class="rcp-card rcp-expl-card">'
        '<div class="rcp-card-title">EXPLANATION</div>'
        f'<p class="rcp-expl">{F.esc(result.explanation)}</p>'
        "</div>"
        "</div>"
        '<div class="rcp-footer">'
        f"<span>MODEL: OFD PROB ENGINE v2.0</span>"
        f"<span>TIMEFRAME: {F.esc(result.selected_timeframe.upper())}</span>"
        "</div>"
        "</div>"
    )
