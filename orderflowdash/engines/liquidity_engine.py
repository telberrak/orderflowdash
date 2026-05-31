from __future__ import annotations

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
        price = snapshot.current_price
        candidates: list[LiquidityLevel] = []

        for label, attr, strength in self.LEVEL_DEFS:
            level_price = getattr(snapshot, attr, None)
            if level_price is None:
                continue
            dist = level_price - price
            side = LiquiditySide.UPSIDE if dist > 0 else LiquiditySide.DOWNSIDE
            candidates.append(
                LiquidityLevel(
                    price=level_price,
                    label=label,
                    side=side,
                    strength=strength,
                    distance_points=abs(dist),
                    distance_ticks=meta.ticks_from_points(abs(dist)),
                )
            )

        swing_levels = self._swing_levels(snapshot, meta)
        candidates.extend(swing_levels)
        candidates.extend(self._equal_levels(snapshot, meta))
        candidates.extend(self._round_numbers(price, meta))
        candidates.extend(self._volume_nodes(snapshot, meta))

        upside = sorted(
            [c for c in candidates if c.side == LiquiditySide.UPSIDE],
            key=lambda x: (x.distance_points, -x.strength),
        )[:8]
        downside = sorted(
            [c for c in candidates if c.side == LiquiditySide.DOWNSIDE],
            key=lambda x: (x.distance_points, -x.strength),
        )[:8]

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

    def _swing_levels(
        self, snapshot: MarketSnapshot, meta: InstrumentMetadata
    ) -> list[LiquidityLevel]:
        bars = snapshot.bars
        if len(bars) < 5:
            return []
        price = snapshot.current_price
        levels: list[LiquidityLevel] = []
        for i in range(2, len(bars) - 2):
            b = bars[i]
            if b.high >= bars[i - 1].high and b.high >= bars[i + 1].high:
                dist = b.high - price
                levels.append(
                    LiquidityLevel(
                        price=b.high,
                        label="Swing High",
                        side=LiquiditySide.UPSIDE if dist > 0 else LiquiditySide.DOWNSIDE,
                        strength=70,
                        distance_points=abs(dist),
                        distance_ticks=meta.ticks_from_points(abs(dist)),
                    )
                )
            if b.low <= bars[i - 1].low and b.low <= bars[i + 1].low:
                dist = b.low - price
                levels.append(
                    LiquidityLevel(
                        price=b.low,
                        label="Swing Low",
                        side=LiquiditySide.UPSIDE if dist > 0 else LiquiditySide.DOWNSIDE,
                        strength=70,
                        distance_points=abs(dist),
                        distance_ticks=meta.ticks_from_points(abs(dist)),
                    )
                )
        return levels

    def _equal_levels(
        self, snapshot: MarketSnapshot, meta: InstrumentMetadata
    ) -> list[LiquidityLevel]:
        bars = snapshot.bars[-20:] if snapshot.bars else []
        if len(bars) < 4:
            return []
        price = snapshot.current_price
        highs = [b.high for b in bars]
        lows = [b.low for b in bars]
        levels: list[LiquidityLevel] = []
        tick = meta.tick_size

        for h in highs:
            matches = sum(1 for x in highs if abs(x - h) <= tick * 2)
            if matches >= 2:
                dist = h - price
                levels.append(
                    LiquidityLevel(
                        price=h,
                        label="Equal Highs",
                        side=LiquiditySide.UPSIDE if dist > 0 else LiquiditySide.DOWNSIDE,
                        strength=78,
                        distance_points=abs(dist),
                        distance_ticks=meta.ticks_from_points(abs(dist)),
                    )
                )
                break

        for lo in lows:
            matches = sum(1 for x in lows if abs(x - lo) <= tick * 2)
            if matches >= 2:
                dist = lo - price
                levels.append(
                    LiquidityLevel(
                        price=lo,
                        label="Equal Lows",
                        side=LiquiditySide.UPSIDE if dist > 0 else LiquiditySide.DOWNSIDE,
                        strength=78,
                        distance_points=abs(dist),
                        distance_ticks=meta.ticks_from_points(abs(dist)),
                    )
                )
                break

        return levels

    def _volume_nodes(
        self, snapshot: MarketSnapshot, meta: InstrumentMetadata
    ) -> list[LiquidityLevel]:
        price = snapshot.current_price
        levels: list[LiquidityLevel] = []

        for hvn_price in snapshot.hvn_levels:
            dist = hvn_price - price
            levels.append(
                LiquidityLevel(
                    price=hvn_price,
                    label="HVN",
                    side=LiquiditySide.UPSIDE if dist > 0 else LiquiditySide.DOWNSIDE,
                    strength=72,
                    distance_points=abs(dist),
                    distance_ticks=meta.ticks_from_points(abs(dist)),
                )
            )

        for lvn_price in snapshot.lvn_levels:
            dist = lvn_price - price
            levels.append(
                LiquidityLevel(
                    price=lvn_price,
                    label="LVN",
                    side=LiquiditySide.UPSIDE if dist > 0 else LiquiditySide.DOWNSIDE,
                    strength=68,
                    distance_points=abs(dist),
                    distance_ticks=meta.ticks_from_points(abs(dist)),
                )
            )

        return levels

    def _round_numbers(
        self, price: float, meta: InstrumentMetadata
    ) -> list[LiquidityLevel]:
        levels: list[LiquidityLevel] = []
        step = max(meta.tick_size * 40, 1.0)
        base = round(price / step) * step
        for offset in (-step, step, -2 * step, 2 * step):
            rn = meta.round_to_tick(base + offset)
            dist = rn - price
            if abs(dist) < meta.tick_size:
                continue
            levels.append(
                LiquidityLevel(
                    price=rn,
                    label="Round Number",
                    side=LiquiditySide.UPSIDE if dist > 0 else LiquiditySide.DOWNSIDE,
                    strength=65,
                    distance_points=abs(dist),
                    distance_ticks=meta.ticks_from_points(abs(dist)),
                )
            )
        return levels
