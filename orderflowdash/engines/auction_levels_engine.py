from __future__ import annotations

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
        price = snapshot.current_price
        levels: list[LevelDistance] = []

        for label, attr in self.LEVEL_LABELS:
            level_price = getattr(snapshot, attr, None)
            if level_price is None:
                continue
            dist_pts = price - level_price
            levels.append(
                LevelDistance(
                    label=label,
                    price=level_price,
                    distance_points=dist_pts,
                    distance_ticks=meta.ticks_from_points(abs(dist_pts)),
                )
            )

        value_position = self._classify_value(price, snapshot.vah, snapshot.val)
        vwap_position = self._classify_vwap(price, snapshot.vwap)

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

    def _classify_value(
        self, price: float, vah: float | None, val: float | None
    ) -> ValuePosition:
        if vah is None or val is None:
            return ValuePosition.INSIDE_VALUE
        if price > vah:
            return ValuePosition.ABOVE_VALUE
        if price < val:
            return ValuePosition.BELOW_VALUE
        return ValuePosition.INSIDE_VALUE

    def _classify_vwap(self, price: float, vwap: float | None) -> VwapPosition | None:
        if vwap is None:
            return None
        return VwapPosition.ABOVE_VWAP if price >= vwap else VwapPosition.BELOW_VWAP
