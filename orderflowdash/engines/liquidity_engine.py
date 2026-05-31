from __future__ import annotations

import math
from dataclasses import dataclass

from orderflowdash.data.market_state import MarketSnapshot
from orderflowdash.models.instrument_metadata import InstrumentMetadata
from orderflowdash.models.liquidity_level import LiquidityLevel, LiquiditySide


@dataclass
class LiquidityResult:
    upside: list[LiquidityLevel]
    downside: list[LiquidityLevel]
    nearest_upside: LiquidityLevel | None
    nearest_downside: LiquidityLevel | None
    summary: str


class LiquidityEngine:
    """Section 5 — Liquidity targets ranked by proximity and significance."""

    MAX_LEVELS_PER_SIDE = 4
    MERGE_TICKS = 2

    LEVEL_DEFS = (
        ("PDH", "pdh", 90),
        ("PDL", "pdl", 90),
        ("ONH", "onh", 85),
        ("ONL", "onl", 85),
        ("Session High", "session_high", 80),
        ("Session Low", "session_low", 80),
        ("VWAP", "vwap", 75),
        ("VAH", "vah", 88),
        ("VAL", "val", 88),
        ("POC", "poc", 82),
    )

    def analyze(self, snapshot: MarketSnapshot, meta: InstrumentMetadata) -> LiquidityResult:
        price = self._latest_price(snapshot)
        candidates: list[LiquidityLevel] = []

        for label, attr, strength in self.LEVEL_DEFS:
            level_price = getattr(snapshot, attr, None)
            level = self._level_from_price(level_price, label, strength, price, meta)
            if level is not None:
                candidates.append(level)

        candidates.extend(self._swing_levels(snapshot, meta, price))
        candidates.extend(self._equal_levels(snapshot, meta, price))
        candidates.extend(self._volume_nodes(snapshot, meta, price))
        candidates.extend(self._round_numbers(price, meta))

        upside = self._finalize_side(
            [c for c in candidates if c.side == LiquiditySide.UPSIDE],
            meta,
        )
        downside = self._finalize_side(
            [c for c in candidates if c.side == LiquiditySide.DOWNSIDE],
            meta,
        )

        nearest_up = upside[0] if upside else None
        nearest_down = downside[0] if downside else None

        parts = []
        if nearest_up:
            parts.append(f"↑ {nearest_up.label} ({nearest_up.distance_ticks}t)")
        if nearest_down:
            parts.append(f"↓ {nearest_down.label} ({nearest_down.distance_ticks}t)")

        return LiquidityResult(
            upside=upside,
            downside=downside,
            nearest_upside=nearest_up,
            nearest_downside=nearest_down,
            summary=" | ".join(parts) if parts else "No liquidity mapped",
        )

    def _latest_price(self, snapshot: MarketSnapshot) -> float:
        if snapshot.recent_ticks:
            return snapshot.recent_ticks[-1].price
        if snapshot.bars:
            return snapshot.bars[-1].close
        return snapshot.current_price

    def _valid_price(self, value: float | None) -> bool:
        if value is None:
            return False
        try:
            return math.isfinite(float(value))
        except (TypeError, ValueError):
            return False

    def _level_from_price(
        self,
        level_price: float | None,
        label: str,
        strength: float,
        current_price: float,
        meta: InstrumentMetadata,
    ) -> LiquidityLevel | None:
        if not self._valid_price(level_price):
            return None
        price = float(level_price)
        if price > current_price:
            side = LiquiditySide.UPSIDE
        elif price < current_price:
            side = LiquiditySide.DOWNSIDE
        else:
            return None

        dist_pts = abs(price - current_price)
        return LiquidityLevel(
            price=price,
            label=label,
            side=side,
            strength=strength,
            distance_points=round(dist_pts, 4),
            distance_ticks=meta.ticks_from_points(dist_pts),
        )

    def _finalize_side(
        self,
        levels: list[LiquidityLevel],
        meta: InstrumentMetadata,
    ) -> list[LiquidityLevel]:
        sorted_levels = sorted(
            levels,
            key=lambda x: (x.distance_points, -x.strength),
        )
        merged = self._merge_nearby(sorted_levels, meta)
        return merged[: self.MAX_LEVELS_PER_SIDE]

    def _merge_nearby(
        self,
        levels: list[LiquidityLevel],
        meta: InstrumentMetadata,
    ) -> list[LiquidityLevel]:
        if not levels:
            return []
        merge_dist = meta.tick_size * self.MERGE_TICKS
        kept: list[LiquidityLevel] = []
        for level in levels:
            if any(abs(level.price - existing.price) <= merge_dist for existing in kept):
                continue
            kept.append(level)
        return kept

    def _swing_levels(
        self,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        price: float,
    ) -> list[LiquidityLevel]:
        bars = snapshot.bars
        if len(bars) < 5:
            return []
        levels: list[LiquidityLevel] = []
        for i in range(2, len(bars) - 2):
            b = bars[i]
            if b.high >= bars[i - 1].high and b.high >= bars[i + 1].high:
                level = self._level_from_price(b.high, "Swing High", 70, price, meta)
                if level is not None:
                    levels.append(level)
            if b.low <= bars[i - 1].low and b.low <= bars[i + 1].low:
                level = self._level_from_price(b.low, "Swing Low", 70, price, meta)
                if level is not None:
                    levels.append(level)
        return levels

    def _equal_levels(
        self,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        price: float,
    ) -> list[LiquidityLevel]:
        bars = snapshot.bars[-20:] if snapshot.bars else []
        if len(bars) < 4:
            return []
        tick = meta.tick_size
        highs = [b.high for b in bars]
        lows = [b.low for b in bars]
        levels: list[LiquidityLevel] = []
        seen_high: set[float] = set()
        seen_low: set[float] = set()

        for h in highs:
            cluster = round(h / tick) * tick
            if cluster in seen_high:
                continue
            matches = sum(1 for x in highs if abs(x - h) <= tick * self.MERGE_TICKS)
            if matches >= 2:
                seen_high.add(cluster)
                level = self._level_from_price(h, "Equal Highs", 78, price, meta)
                if level is not None:
                    levels.append(level)

        for lo in lows:
            cluster = round(lo / tick) * tick
            if cluster in seen_low:
                continue
            matches = sum(1 for x in lows if abs(x - lo) <= tick * self.MERGE_TICKS)
            if matches >= 2:
                seen_low.add(cluster)
                level = self._level_from_price(lo, "Equal Lows", 78, price, meta)
                if level is not None:
                    levels.append(level)

        return levels

    def _volume_nodes(
        self,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        price: float,
    ) -> list[LiquidityLevel]:
        levels: list[LiquidityLevel] = []

        for hvn_price in snapshot.hvn_levels:
            level = self._level_from_price(hvn_price, "HVN", 72, price, meta)
            if level is not None:
                levels.append(level)

        for lvn_price in snapshot.lvn_levels:
            level = self._level_from_price(lvn_price, "LVN", 68, price, meta)
            if level is not None:
                levels.append(level)

        return levels

    def _round_numbers(
        self,
        price: float,
        meta: InstrumentMetadata,
    ) -> list[LiquidityLevel]:
        levels: list[LiquidityLevel] = []
        step = max(meta.tick_size * 40, 1.0)
        base = round(price / step) * step
        for offset in (-step, step, -2 * step, 2 * step):
            rn = meta.round_to_tick(base + offset)
            level = self._level_from_price(rn, "Round Number", 65, price, meta)
            if level is not None:
                levels.append(level)
        return levels
