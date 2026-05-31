"""Day type engine — session classification, quality, open type, balance."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from orderflowdash.data.market_state import DayType, MarketSnapshot
from orderflowdash.engines.market_structure_engine import MarketStructureResult
from orderflowdash.models.instrument_metadata import InstrumentMetadata


class DayQuality(str, Enum):
    GOOD = "GOOD"
    FAIR = "FAIR"
    POOR = "POOR"


DAY_TYPE_LABELS = {
    DayType.TREND_UP: "TREND DAY UP",
    DayType.TREND_DOWN: "TREND DAY DOWN",
    DayType.BALANCE: "BALANCE DAY",
    DayType.RANGE: "RANGE DAY",
    DayType.DOUBLE_DISTRIBUTION: "DOUBLE DISTRIBUTION",
    DayType.FAILED_BREAKOUT: "FAILED BREAKOUT DAY",
    DayType.INSIDE: "INSIDE DAY",
}


@dataclass
class DayTypeResult:
    day_type_label: str
    day_type_key: DayType
    day_quality: DayQuality
    open_type: str
    inside_day: str
    balance_status: str


class DayTypeEngine:
    """Derive day-type intel from structure engine output and session levels."""

    def analyze(
        self,
        snapshot: MarketSnapshot,
        structure: MarketStructureResult,
        meta: InstrumentMetadata,
    ) -> DayTypeResult:
        day_type = structure.day_type
        return DayTypeResult(
            day_type_label=DAY_TYPE_LABELS.get(day_type, day_type.value.upper()),
            day_type_key=day_type,
            day_quality=self._day_quality(day_type, snapshot, structure),
            open_type=self._open_type(snapshot, meta),
            inside_day=self._inside_day(snapshot),
            balance_status=self._balance_status(snapshot, meta),
        )

    def _day_quality(
        self,
        day_type: DayType,
        snapshot: MarketSnapshot,
        structure: MarketStructureResult,
    ) -> DayQuality:
        bars = snapshot.bars
        if day_type == DayType.FAILED_BREAKOUT:
            return DayQuality.POOR

        if day_type in (DayType.TREND_UP, DayType.TREND_DOWN):
            session_range = self._session_range(snapshot)
            if session_range <= 0 or len(bars) < 3:
                return DayQuality.FAIR
            move = abs(bars[-1].close - bars[0].open)
            move_pct = move / session_range
            bias = structure.bias_score if structure.bias_score is not None else 50.0
            aligned = (
                day_type == DayType.TREND_UP and bias >= 55
            ) or (
                day_type == DayType.TREND_DOWN and bias <= 45
            )
            if move_pct >= 0.65 and aligned:
                return DayQuality.GOOD
            if move_pct >= 0.45:
                return DayQuality.FAIR
            return DayQuality.POOR

        if day_type == DayType.DOUBLE_DISTRIBUTION:
            return DayQuality.FAIR
        if day_type == DayType.INSIDE:
            return DayQuality.FAIR
        if day_type == DayType.BALANCE:
            return DayQuality.FAIR
        return DayQuality.FAIR

    def _open_type(self, snapshot: MarketSnapshot, meta: InstrumentMetadata) -> str:
        bars = snapshot.bars
        if not bars:
            return "UNKNOWN"

        open_p = bars[0].open
        close_p = bars[-1].close
        pdc = snapshot.pdc
        vwap = snapshot.vwap
        probe = bars[: min(3, len(bars))]

        early_move = probe[-1].close - open_p
        early_range = max(b.high for b in probe) - min(b.low for b in probe)
        if early_range <= 0:
            early_range = meta.tick_size

        if pdc is not None:
            opened_above = open_p > pdc + meta.points_from_ticks(2)
            opened_below = open_p < pdc - meta.points_from_ticks(2)
        else:
            opened_above = opened_below = False

        if early_move > early_range * 0.55 and opened_above:
            return "OPEN DRIVE UP"
        if early_move < -early_range * 0.55 and opened_below:
            return "OPEN DRIVE DOWN"
        if opened_above and close_p >= open_p:
            return "AUCTION UP"
        if opened_below and close_p <= open_p:
            return "AUCTION DOWN"
        if vwap is not None and abs(open_p - vwap) <= meta.points_from_ticks(8):
            return "BALANCE OPEN"
        if early_move > 0:
            return "AUCTION UP"
        if early_move < 0:
            return "AUCTION DOWN"
        return "BALANCE OPEN"

    def _inside_day(self, snapshot: MarketSnapshot) -> str:
        pdh, pdl = snapshot.pdh, snapshot.pdl
        sh, sl = snapshot.session_high, snapshot.session_low
        if pdh is not None and pdl is not None and sh is not None and sl is not None:
            return "YES" if sh <= pdh and sl >= pdl else "NO"
        return "NO"

    def _balance_status(self, snapshot: MarketSnapshot, meta: InstrumentMetadata) -> str:
        pdh, pdl = snapshot.pdh, snapshot.pdl
        sh, sl = snapshot.session_high, snapshot.session_low
        price = snapshot.current_price

        if pdh is None or pdl is None or sh is None or sl is None:
            val, vah = snapshot.val, snapshot.vah
            if val is not None and vah is not None:
                if price > vah:
                    return "OUTSIDE"
                if price < val:
                    return "OUTSIDE"
                return "INSIDE"
            return "OUTSIDE"

        near = meta.points_from_ticks(8)
        if sh <= pdh and sl >= pdl:
            return "INSIDE"
        if sh > pdh + near or sl < pdl - near:
            return "OUTSIDE"
        if abs(price - pdh) <= near or abs(price - pdl) <= near:
            return "TESTING"
        if sh > pdh or sl < pdl:
            return "OUTSIDE"
        return "INSIDE"

    def _session_range(self, snapshot: MarketSnapshot) -> float:
        if snapshot.session_high is not None and snapshot.session_low is not None:
            return max(snapshot.session_high - snapshot.session_low, 0.0)
        bars = snapshot.bars
        if not bars:
            return 0.0
        return max(max(b.high for b in bars) - min(b.low for b in bars), 0.0)
