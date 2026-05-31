from __future__ import annotations

import math
from dataclasses import dataclass

from orderflowdash.data.market_state import MarketSnapshot, ValuePosition, VwapPosition
from orderflowdash.models.instrument_metadata import InstrumentMetadata


@dataclass
class LevelDistance:
    label: str
    price: float
    distance_points: float
    distance_ticks: int


@dataclass
class AuctionMapResult:
    current_price: float
    levels: list[LevelDistance]
    value_position: ValuePosition
    vwap_position: VwapPosition | None
    nearest_support: LevelDistance | None
    nearest_resistance: LevelDistance | None
    summary: str


class AuctionLevelsEngine:
    """Section 1 — Auction Map: context, value, VWAP, support/resistance."""

    LEVEL_LABELS = (
        ("PDH", "pdh"),
        ("PDL", "pdl"),
        ("PDC", "pdc"),
        ("ONH", "onh"),
        ("ONL", "onl"),
        ("VWAP", "vwap"),
        ("POC", "poc"),
        ("VAH", "vah"),
        ("VAL", "val"),
        ("Weekly High", "weekly_high"),
        ("Weekly Low", "weekly_low"),
    )

    def analyze(self, snapshot: MarketSnapshot, meta: InstrumentMetadata) -> AuctionMapResult:
        price = self._latest_trade_price(snapshot)
        levels: list[LevelDistance] = []

        for label, attr in self.LEVEL_LABELS:
            level_price = getattr(snapshot, attr, None)
            if not self._valid_price(level_price):
                continue
            dist_pts = float(level_price) - price
            levels.append(
                LevelDistance(
                    label=label,
                    price=float(level_price),
                    distance_points=round(dist_pts, 4),
                    distance_ticks=meta.ticks_from_points(abs(dist_pts)),
                )
            )

        value_position = self._classify_value(price, snapshot.vah, snapshot.val)
        vwap_position = self._classify_vwap(price, snapshot.vwap, meta.tick_size)

        below = [lv for lv in levels if lv.price < price]
        above = [lv for lv in levels if lv.price > price]
        nearest_support = min(below, key=lambda x: abs(x.distance_points), default=None)
        nearest_resistance = min(above, key=lambda x: abs(x.distance_points), default=None)

        summary_parts = [value_position.value]
        if vwap_position:
            summary_parts.append(vwap_position.value)
        if nearest_support:
            summary_parts.append(f"S: {nearest_support.label}")
        if nearest_resistance:
            summary_parts.append(f"R: {nearest_resistance.label}")

        return AuctionMapResult(
            current_price=price,
            levels=levels,
            value_position=value_position,
            vwap_position=vwap_position,
            nearest_support=nearest_support,
            nearest_resistance=nearest_resistance,
            summary=" | ".join(summary_parts),
        )

    def _latest_trade_price(self, snapshot: MarketSnapshot) -> float:
        if snapshot.recent_ticks:
            return snapshot.recent_ticks[-1].price
        return snapshot.current_price

    def _valid_price(self, value: float | None) -> bool:
        if value is None:
            return False
        try:
            return math.isfinite(float(value))
        except (TypeError, ValueError):
            return False

    def _classify_value(
        self, price: float, vah: float | None, val: float | None
    ) -> ValuePosition:
        if not self._valid_price(vah) or not self._valid_price(val):
            return ValuePosition.INSIDE_VALUE
        if price > float(vah):
            return ValuePosition.ABOVE_VALUE
        if price < float(val):
            return ValuePosition.BELOW_VALUE
        return ValuePosition.INSIDE_VALUE

    def _classify_vwap(
        self, price: float, vwap: float | None, tick_size: float
    ) -> VwapPosition | None:
        if not self._valid_price(vwap):
            return None
        vwap_f = float(vwap)
        if tick_size > 0 and abs(price - vwap_f) <= tick_size:
            return VwapPosition.AT_VWAP
        if price > vwap_f:
            return VwapPosition.ABOVE_VWAP
        return VwapPosition.BELOW_VWAP
