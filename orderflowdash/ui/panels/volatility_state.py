"""Volatility State intel panel — ATR, range, completion, vs 30D avg."""

from __future__ import annotations

from orderflowdash.engines.volatility_engine import VolatilityResult, VolatilityState
from orderflowdash.ui import format as F


def _fmt_points(value: float | None) -> str:
    if value is None:
        return F.NAN
    return f"{value:.2f}"


def _fmt_pct(value: float | None, *, signed: bool = False) -> str:
    if value is None:
        return F.NAN
    if signed:
        sign = "+" if value >= 0 else ""
        return f"{sign}{value:.0f}%"
    return f"{value:.0f}%"


def _state_cls(state: VolatilityState) -> str:
    if state == VolatilityState.LOW:
        return "neutral"
    if state == VolatilityState.NORMAL:
        return "info"
    if state == VolatilityState.HIGH:
        return "amber"
    return "bear"


def _completion_cls(pct: float | None) -> str:
    if pct is None:
        return "neutral"
    if pct >= 70:
        return "amber"
    return "neutral"


def _vs_cls(pct: float | None) -> str:
    if pct is None:
        return "neutral"
    if pct >= 10:
        return "amber"
    if pct <= -10:
        return "info"
    return "neutral"


def _row(label: str, value: str, cls: str = "neutral") -> str:
    return (
        f'<div class="vol-row">'
        f"<span>{F.esc(label)}</span>"
        f'<span class="vol-val {cls}">{F.esc(value)}</span>'
        f"</div>"
    )


def render_volatility_panel(result: VolatilityResult) -> str:
    atr_label = f"ATR (14) {result.atr_timeframe}"
    rows = [
        _row(atr_label, _fmt_points(result.atr_14)),
        _row("TODAY'S RANGE", _fmt_points(result.todays_range)),
        _row(
            "RANGE COMPLETION",
            _fmt_pct(result.range_completion_pct),
            _completion_cls(result.range_completion_pct),
        ),
        _row(
            "VS 30D AVG",
            _fmt_pct(result.vs_30d_avg_pct, signed=True),
            _vs_cls(result.vs_30d_avg_pct),
        ),
        _row(
            "VOLATILITY STATE",
            result.volatility_state.value,
            _state_cls(result.volatility_state),
        ),
    ]
    return f'<div class="vol-panel">{"".join(rows)}</div>'
