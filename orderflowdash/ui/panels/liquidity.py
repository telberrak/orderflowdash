"""Liquidity Pool (Nearest) panel — upside/downside level ladder."""

from __future__ import annotations

from orderflowdash.data.market_state import MarketSnapshot
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.models.liquidity_level import LiquidityLevel
from orderflowdash.ui import format as F


def _display_label(level: LiquidityLevel, snapshot: MarketSnapshot) -> str:
    label = level.label
    if label == "Session High" and snapshot.vah is not None and level.price > snapshot.vah:
        return "VAH EXT"
    if label == "Session Low" and snapshot.val is not None and level.price < snapshot.val:
        return "VAL EXT"
    mapping = {
        "Equal Highs": "EQ HIGH",
        "Equal Lows": "EQ LOW",
        "Session High": "SESS HIGH",
        "Session Low": "SESS LOW",
        "Swing High": "SWING H",
        "Swing Low": "SWING L",
        "Round Number": "ROUND",
    }
    if label in mapping:
        return mapping[label]
    return label.upper()


def _row_html(level: LiquidityLevel, snapshot: MarketSnapshot) -> str:
    dist_txt = f"{level.distance_points:.2f} pts ({level.distance_ticks}t)"
    return (
        f'<div class="liq-row">'
        f'<span class="liq-price">{level.price:.2f}</span>'
        f'<span class="liq-label">{F.esc(_display_label(level, snapshot))}</span>'
        f'<span class="liq-dist">{F.esc(dist_txt)}</span>'
        f"</div>"
    )


def _section(title: str, levels: list[LiquidityLevel], snapshot: MarketSnapshot) -> str:
    rows = "".join(_row_html(level, snapshot) for level in levels)
    return (
        f'<div class="liq-section">'
        f'<div class="liq-section-title">{F.esc(title)}</div>'
        f"{rows}"
        f"</div>"
    )


def render_liquidity_panel(liquidity: LiquidityResult, snapshot: MarketSnapshot) -> str:
    return (
        '<div class="liq-panel">'
        f'{_section("UPSIDE LIQUIDITY", liquidity.upside, snapshot)}'
        '<div class="liq-divider"></div>'
        f'{_section("DOWNSIDE LIQUIDITY", liquidity.downside, snapshot)}'
        "</div>"
    )
