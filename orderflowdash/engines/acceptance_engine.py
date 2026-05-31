"""Acceptance / Rejection level evaluation engine."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from orderflowdash.data.market_state import Bar, MarketSnapshot
from orderflowdash.models.instrument_metadata import InstrumentMetadata

Status = str  # ACCEPTED | TESTING | REJECTED | NOT REACHED | N/A

LEVEL_LABELS = (
    "VWAP",
    "VAH",
    "VAL",
    "ONH",
    "ONL",
    "PDH",
    "PDL",
    "SESSION HIGH",
    "SESSION LOW",
)


@dataclass
class LevelAcceptance:
    label: str
    status: Status


@dataclass
class AcceptanceResult:
    levels: list[LevelAcceptance] = field(default_factory=list)
    latest_break: str = "NONE"
    failed_auction: str = "NONE"
    rejection_level: str = "NONE"
    current_price: float = 0.0


class AcceptanceEngine:
    """Evaluate acceptance, testing, and rejection at key auction levels."""

    HOLD_CANDLES = 3

    DISPLAY_ROWS = (
        ("ABOVE VWAP", "VWAP", "above"),
        ("ABOVE VAH", "VAH", "above"),
        ("BELOW VAL", "VAL", "below"),
        ("AT ONH", "ONH", "at_above"),
        ("AT ONL", "ONL", "at_below"),
        ("AT PDH", "PDH", "at_above"),
        ("AT PDL", "PDL", "at_below"),
        ("AT SESSION HIGH", "SESSION HIGH", "at_above"),
        ("AT SESSION LOW", "SESSION LOW", "at_below"),
    )

    def analyze(self, snapshot: MarketSnapshot, meta: InstrumentMetadata) -> AcceptanceResult:
        price = self._latest_price(snapshot)
        bars = list(snapshot.bars or [])
        tick = meta.tick_size

        level_prices = {
            "VWAP": snapshot.vwap,
            "VAH": snapshot.vah,
            "VAL": snapshot.val,
            "ONH": snapshot.onh,
            "ONL": snapshot.onl,
            "PDH": snapshot.pdh,
            "PDL": snapshot.pdl,
            "SESSION HIGH": snapshot.session_high,
            "SESSION LOW": snapshot.session_low,
        }

        statuses: dict[str, Status] = {}
        for label in LEVEL_LABELS:
            level = level_prices.get(label)
            if not self._valid_price(level):
                statuses[label] = "N/A"
                continue

            if label == "VWAP":
                statuses[label] = self._above_vwap(price, float(level), bars, tick)
            elif label == "VAH":
                statuses[label] = self._above_vah(
                    price, float(level), snapshot.val, bars, tick
                )
            elif label == "VAL":
                statuses[label] = self._below_val(
                    price, float(level), snapshot.vah, bars, tick
                )
            elif label in ("ONH", "PDH", "SESSION HIGH"):
                statuses[label] = self._at_resistance(price, float(level), bars, tick)
            else:
                statuses[label] = self._at_support(price, float(level), bars, tick)

        failed, rejection, latest = self._footer_state(
            price, bars, tick, level_prices, statuses
        )

        rows = [
            LevelAcceptance(row_label, statuses[key])
            for row_label, key, _ in self.DISPLAY_ROWS
        ]

        return AcceptanceResult(
            levels=rows,
            latest_break=latest,
            failed_auction=failed,
            rejection_level=rejection,
            current_price=price,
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

    def _holds_above(self, bars: list[Bar], level: float, n: int | None = None) -> bool:
        count = n or self.HOLD_CANDLES
        if len(bars) < count:
            return False
        return all(b.close > level for b in bars[-count:])

    def _holds_below(self, bars: list[Bar], level: float, n: int | None = None) -> bool:
        count = n or self.HOLD_CANDLES
        if len(bars) < count:
            return False
        return all(b.close < level for b in bars[-count:])

    def _broke_above_then_closed_below(self, bars: list[Bar], level: float) -> bool:
        if len(bars) < 2:
            return False
        broke = any(b.high > level for b in bars[:-1])
        return broke and bars[-1].close < level

    def _broke_below_then_closed_above(self, bars: list[Bar], level: float) -> bool:
        if len(bars) < 2:
            return False
        broke = any(b.low < level for b in bars[:-1])
        return broke and bars[-1].close > level

    def _broke_and_holds_above(self, bars: list[Bar], level: float) -> bool:
        if not bars:
            return False
        broke = any(b.high > level for b in bars)
        return broke and self._holds_above(bars, level)

    def _broke_and_holds_below(self, bars: list[Bar], level: float) -> bool:
        if not bars:
            return False
        broke = any(b.low < level for b in bars)
        return broke and self._holds_below(bars, level)

    def _above_vwap(self, price: float, vwap: float, bars: list[Bar], tick: float) -> Status:
        if self._broke_above_then_closed_below(bars, vwap):
            return "REJECTED"
        if price > vwap and self._holds_above(bars, vwap):
            return "ACCEPTED"
        if abs(price - vwap) <= 4 * tick:
            return "TESTING"
        return "NOT REACHED"

    def _above_vah(
        self,
        price: float,
        vah: float,
        val: float | None,
        bars: list[Bar],
        tick: float,
    ) -> Status:
        if self._broke_above_vah_returned_inside_value(bars, vah, val):
            return "REJECTED"
        if price > vah and self._holds_above(bars, vah):
            return "ACCEPTED"
        if abs(price - vah) <= 12 * tick:
            return "TESTING"
        return "NOT REACHED"

    def _below_val(
        self,
        price: float,
        val: float,
        vah: float | None,
        bars: list[Bar],
        tick: float,
    ) -> Status:
        if self._broke_below_val_returned_inside_value(bars, val, vah):
            return "REJECTED"
        if price < val and self._holds_below(bars, val):
            return "ACCEPTED"
        if abs(price - val) <= 12 * tick:
            return "TESTING"
        return "NOT REACHED"

    def _at_resistance(
        self, price: float, level: float, bars: list[Bar], tick: float
    ) -> Status:
        if self._broke_above_then_closed_below(bars, level):
            return "REJECTED"
        if self._broke_and_holds_above(bars, level):
            return "ACCEPTED"
        if abs(price - level) <= 40 * tick:
            return "TESTING"
        return "NOT REACHED"

    def _at_support(
        self, price: float, level: float, bars: list[Bar], tick: float
    ) -> Status:
        if self._broke_below_then_closed_above(bars, level):
            return "REJECTED"
        if self._broke_and_holds_below(bars, level):
            return "ACCEPTED"
        if abs(price - level) <= 40 * tick:
            return "TESTING"
        return "NOT REACHED"

    def _broke_above_vah_returned_inside_value(
        self, bars: list[Bar], vah: float, val: float | None
    ) -> bool:
        if not self._broke_above_then_closed_below(bars, vah):
            if not any(b.high > vah for b in bars[:-1]):
                return False
        price = bars[-1].close
        if val is not None and val <= price <= vah:
            return True
        return price < vah and any(b.high > vah for b in bars[:-1])

    def _broke_below_val_returned_inside_value(
        self, bars: list[Bar], val: float, vah: float | None
    ) -> bool:
        if not any(b.low < val for b in bars[:-1]):
            return False
        price = bars[-1].close
        if vah is not None and val <= price <= vah:
            return True
        return price > val and any(b.low < val for b in bars[:-1])

    def _failed_auction_at_level(
        self,
        bars: list[Bar],
        level: float,
        *,
        direction: str,
        val: float | None,
        vah: float | None,
    ) -> bool:
        if len(bars) < 3:
            return False

        if direction == "above":
            if not any(b.high > level for b in bars[:-1]):
                return False
            if bars[-1].close >= level:
                return False
            if val is not None and vah is not None and val <= bars[-1].close <= vah:
                return True
            prior_high = max(b.high for b in bars[:-2]) if len(bars) > 2 else bars[0].high
            prior_low = min(b.low for b in bars[:-2]) if len(bars) > 2 else bars[0].low
            return prior_low <= bars[-1].close <= prior_high

        if not any(b.low < level for b in bars[:-1]):
            return False
        if bars[-1].close <= level:
            return False
        if val is not None and vah is not None and val <= bars[-1].close <= vah:
            return True
        prior_high = max(b.high for b in bars[:-2]) if len(bars) > 2 else bars[0].high
        prior_low = min(b.low for b in bars[:-2]) if len(bars) > 2 else bars[0].low
        return prior_low <= bars[-1].close <= prior_high

    def _footer_state(
        self,
        price: float,
        bars: list[Bar],
        tick: float,
        level_prices: dict[str, float | None],
        statuses: dict[str, Status],
    ) -> tuple[str, str, str]:
        rejections = [
            label
            for label in LEVEL_LABELS
            if statuses.get(label) == "REJECTED"
        ]
        rejection_level = rejections[-1] if rejections else "NONE"

        failed = "NONE"
        val = level_prices.get("VAL")
        vah = level_prices.get("VAH")
        for label, direction in (
            ("VWAP", "above"),
            ("VAH", "above"),
            ("ONH", "above"),
            ("PDH", "above"),
            ("SESSION HIGH", "above"),
            ("VAL", "below"),
            ("ONL", "below"),
            ("PDL", "below"),
            ("SESSION LOW", "below"),
        ):
            level = level_prices.get(label)
            if not self._valid_price(level):
                continue
            val_f = float(val) if self._valid_price(val) else None
            vah_f = float(vah) if self._valid_price(vah) else None
            if self._failed_auction_at_level(
                bars, float(level), direction=direction, val=val_f, vah=vah_f
            ):
                failed = "YES"
                break

        latest = "NONE"
        accepted = [label for label in LEVEL_LABELS if statuses.get(label) == "ACCEPTED"]
        if accepted:
            latest = accepted[-1]
        elif rejections:
            latest = "REJECTED"
        elif failed == "YES":
            latest = "FAILED"

        return failed, rejection_level, latest
