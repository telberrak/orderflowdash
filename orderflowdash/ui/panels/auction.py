"""Auction Map panel — level ladder + price rail."""

from __future__ import annotations

import math

from orderflowdash.data.market_state import MarketSnapshot, ValuePosition, VwapPosition
from orderflowdash.engines.auction_levels_engine import AuctionMapResult, LevelDistance
from orderflowdash.models.instrument_metadata import InstrumentMetadata
from orderflowdash.ui import format as F

LADDER_ORDER = ("PDH", "ONH", "VAH", "POC", "VWAP", "VAL", "ONL", "PDL")
MISSING = "N/A"

DOT_CLASS = {
    "PDH": "dot-red",
    "ONH": "dot-red",
    "VAH": "dot-red",
    "POC": "dot-amber",
    "VWAP": "dot-white",
    "VAL": "dot-cyan",
    "ONL": "dot-cyan",
    "PDL": "dot-cyan",
}

SNAPSHOT_ATTR = {
    "PDH": "pdh",
    "ONH": "onh",
    "VAH": "vah",
    "POC": "poc",
    "VWAP": "vwap",
    "VAL": "val",
    "ONL": "onl",
    "PDL": "pdl",
}


def _value_cls(position: ValuePosition) -> str:
    if position == ValuePosition.ABOVE_VALUE:
        return "bull"
    if position == ValuePosition.BELOW_VALUE:
        return "bear"
    return "info"


def _vwap_cls(position: VwapPosition) -> str:
    if position == VwapPosition.ABOVE_VWAP:
        return "bull"
    if position == VwapPosition.BELOW_VWAP:
        return "bear"
    return "info"


def _valid_price(value: float | None) -> bool:
    if value is None:
        return False
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _side_cls(distance_points: float) -> str:
    if distance_points > 0:
        return "bear"
    if distance_points < 0:
        return "bull"
    return "neutral"


def _format_distance(distance_points: float, ticks: int) -> str:
    return f"{distance_points:+.2f} pts ({ticks}t)"


def _level_map(snapshot: MarketSnapshot) -> dict[str, float | None]:
    return {label: getattr(snapshot, attr, None) for label, attr in SNAPSHOT_ATTR.items()}


def _rail_top_pct(price: float, lo: float, hi: float) -> float:
    if hi <= lo:
        return 50.0
    return max(2.0, min(98.0, (hi - price) / (hi - lo) * 100.0))


def _missing_row(label: str) -> str:
    return (
        f'<div class="auction-row">'
        f"<span>{F.esc(label)}</span>"
        f'<span class="neutral">{MISSING}</span>'
        f'<span class="neutral">{MISSING}</span>'
        f"</div>"
    )


def _distance_row(label: str, level_price: float, distance_points: float, ticks: int) -> str:
    side_cls = _side_cls(distance_points)
    return (
        f'<div class="auction-row">'
        f"<span>{F.esc(label)}</span>"
        f"<span>{level_price:.2f}</span>"
        f'<span class="{side_cls}">{F.esc(_format_distance(distance_points, ticks))}</span>'
        f"</div>"
    )


def _row_for_level(
    label: str,
    lvl: LevelDistance | None,
    raw_price: float | None,
    current_price: float,
    meta: InstrumentMetadata,
) -> str:
    if lvl is not None:
        return _distance_row(label, lvl.price, lvl.distance_points, lvl.distance_ticks)
    if not _valid_price(raw_price):
        return _missing_row(label)
    dist = float(raw_price) - current_price
    ticks = meta.ticks_from_points(abs(dist))
    return _distance_row(label, float(raw_price), dist, ticks)


def render_auction_panel(
    auction: AuctionMapResult,
    snapshot: MarketSnapshot,
    meta: InstrumentMetadata,
) -> str:
    price = auction.current_price
    by_label = {lv.label: lv for lv in auction.levels}
    levels = _level_map(snapshot)

    row_html: list[str] = []
    rail_prices: list[float] = [price]
    for label in LADDER_ORDER:
        lvl = by_label.get(label)
        raw = levels.get(label)
        row_html.append(_row_for_level(label, lvl, raw, price, meta))
        if lvl is not None:
            rail_prices.append(lvl.price)
        elif _valid_price(raw):
            rail_prices.append(float(raw))

    lo = min(rail_prices)
    hi = max(rail_prices)
    pad = (hi - lo) * 0.05 if hi > lo else 1.0
    lo -= pad
    hi += pad

    dots: list[str] = []
    for label in LADDER_ORDER:
        lvl = by_label.get(label)
        lvl_price = lvl.price if lvl is not None else levels.get(label)
        if not _valid_price(lvl_price):
            continue
        top = _rail_top_pct(float(lvl_price), lo, hi)
        dot_cls = DOT_CLASS.get(label, "dot-cyan")
        dots.append(
            f'<div class="rail-marker" style="top:{top:.1f}%">'
            f'<span class="rail-dot {dot_cls}"></span>'
            f'<span class="rail-lbl">{F.esc(label)}</span></div>'
        )

    price_top = _rail_top_pct(price, lo, hi)
    dots.append(
        f'<div class="rail-marker rail-current" style="top:{price_top:.1f}%">'
        f'<span class="rail-flag">{price:.2f}</span></div>'
    )

    value_line = (
        f'<div class="auction-ctx {_value_cls(auction.value_position)}">'
        f"{F.esc(auction.value_position.value.upper())}</div>"
    )
    vwap_line = ""
    if auction.vwap_position is not None:
        vwap_line = (
            f'<div class="auction-ctx {_vwap_cls(auction.vwap_position)}">'
            f"{F.esc(auction.vwap_position.value.upper())}</div>"
        )

    return (
        '<div class="auction-panel">'
        '<div class="auction-head">'
        f'<div class="auction-price">{price:.2f}</div>'
        '<div class="auction-price-lbl">CURRENT PRICE</div>'
        f"{value_line}{vwap_line}"
        "</div>"
        '<div class="auction-split">'
        f'<div class="auction-levels">{"".join(row_html)}</div>'
        '<div class="auction-rail">'
        '<div class="rail-cap">HIGHER PRICE</div>'
        '<div class="rail-track">'
        '<div class="rail-line"></div>'
        f'{"".join(dots)}'
        "</div>"
        '<div class="rail-cap">LOWER PRICE</div>'
        "</div>"
        "</div>"
        "</div>"
    )
