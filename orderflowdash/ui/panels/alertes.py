"""ALERTES intel panel — chronological trading event log."""

from __future__ import annotations

from orderflowdash.engines.alert_log_engine import AlertLogEntry
from orderflowdash.ui import format as F


def _level_cls(severity: str) -> str:
    if severity == "WARN":
        return "warn"
    if severity in ("CRITICAL", "CRIT"):
        return "critical"
    return "info"


def _row(entry: AlertLogEntry) -> str:
    cls = _level_cls(entry.severity)
    return (
        f'<div class="alt-row {cls}">'
        f'<span class="alt-time">{F.esc(entry.time_label())}</span>'
        f'<span class="alt-level">[{F.esc(entry.severity)}]</span>'
        f'<span class="alt-cat">[{F.esc(entry.category)}]</span>'
        f'<span class="alt-msg">{F.esc(entry.message)}</span>'
        f"</div>"
    )


def render_alertes_panel(entries: list[AlertLogEntry]) -> str:
    if not entries:
        return (
            '<div class="alt-panel">'
            '<div class="alt-row info">'
            '<span class="alt-time">--:--:--</span>'
            '<span class="alt-level">[INFO]</span>'
            '<span class="alt-cat">[SYSTEM]</span>'
            '<span class="alt-msg">No active alerts</span>'
            "</div></div>"
        )
    rows = "".join(_row(entry) for entry in entries)
    return f'<div class="alt-panel">{rows}</div>'
