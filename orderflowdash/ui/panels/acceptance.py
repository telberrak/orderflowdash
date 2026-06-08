"""Acceptance / Rejection panel — level acceptance states + break summary."""

from __future__ import annotations

from orderflowdash.engines.acceptance_engine import AcceptanceResult
from orderflowdash.ui import format as F

StatusCls = str


def _status_cls(status: str) -> StatusCls:
    key = status.upper()
    if key == "ACCEPTED":
        return "bull"
    if key == "TESTING":
        return "amber"
    if key in ("NOT REACHED", "N/A"):
        return "neutral"
    if key == "REJECTED":
        return "bear"
    if key == "NONE":
        return "info"
    if key == "YES":
        return "amber"
    if key == "FAILED":
        return "bear"
    return "neutral"


def _row_html(label: str, status: str) -> str:
    cls = _status_cls(status)
    return (
        f'<div class="accept-row">'
        f"<span>{F.esc(label)}</span>"
        f'<span class="accept-val {cls}">{F.esc(status.upper())}</span>'
        f"</div>"
    )


def _display_status(status: str) -> str:
    key = status.upper()
    if key == "REJECTED":
        return "REJECTED · PRIOR TEST"
    if key == "ACCEPTED":
        return "ACCEPTED · HOLDING"
    if key == "TESTING":
        return "TESTING · AT LEVEL"
    return key


def render_acceptance_panel(result: AcceptanceResult) -> str:
    top_html = "".join(_row_html(row.label, _display_status(row.status)) for row in result.levels)
    bottom_rows = (
        ("LATEST BREAK", result.latest_break),
        ("FAILED AUCTION", result.failed_auction),
        ("REJECTION LEVEL", result.rejection_level),
    )
    bottom_html = "".join(_row_html(label, status) for label, status in bottom_rows)

    return (
        '<div class="accept-panel">'
        '<div class="accept-note">Each row = outcome of the last test at that level (not one global state).</div>'
        f'<div class="accept-section">{top_html}</div>'
        '<div class="accept-divider"></div>'
        f'<div class="accept-section">{bottom_html}</div>'
        "</div>"
    )
