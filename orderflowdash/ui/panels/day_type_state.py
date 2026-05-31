"""Day Type intel panel — headline day type + quality rows."""

from __future__ import annotations

from orderflowdash.data.market_state import DayType
from orderflowdash.engines.day_type_engine import DayQuality, DayTypeResult
from orderflowdash.ui import format as F


def _headline_cls(day_type: DayType) -> str:
    if day_type == DayType.TREND_UP:
        return "bull"
    if day_type == DayType.TREND_DOWN:
        return "bear"
    if day_type in (DayType.FAILED_BREAKOUT,):
        return "bear"
    if day_type in (DayType.BALANCE, DayType.DOUBLE_DISTRIBUTION):
        return "amber"
    if day_type == DayType.INSIDE:
        return "info"
    return "neutral"


def _quality_cls(quality: DayQuality) -> str:
    if quality == DayQuality.GOOD:
        return "bull"
    if quality == DayQuality.POOR:
        return "bear"
    return "neutral"


def _row(label: str, value: str, cls: str = "neutral") -> str:
    return (
        f'<div class="day-row">'
        f"<span>{F.esc(label)}</span>"
        f'<span class="day-val {cls}">{F.esc(value)}</span>'
        f"</div>"
    )


def render_day_type_panel(result: DayTypeResult) -> str:
    headline_cls = _headline_cls(result.day_type_key)
    rows = [
        _row("DAY QUALITY", result.day_quality.value, _quality_cls(result.day_quality)),
        _row("OPEN TYPE", result.open_type),
        _row("INSIDE DAY", result.inside_day),
        _row("BALANCE STATUS", result.balance_status),
    ]
    return (
        f'<div class="day-panel">'
        f'<div class="day-headline {headline_cls}">{F.esc(result.day_type_label)}</div>'
        f"{''.join(rows)}"
        f"</div>"
    )
