"""Volatility state engine — ATR, session range, range completion."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from orderflowdash.data.market_state import Bar, MarketSnapshot
from orderflowdash.models.instrument_metadata import InstrumentMetadata


class VolatilityState(str, Enum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    EXTREME = "EXTREME"


@dataclass
class VolatilityResult:
    atr_14: float | None
    atr_timeframe: str
    todays_range: float | None
    range_completion_pct: float | None
    vs_30d_avg_pct: float | None
    volatility_state: VolatilityState
    expected_range: float | None = None


def true_range(current: Bar, previous_close: float) -> float:
    return max(
        current.high - current.low,
        abs(current.high - previous_close),
        abs(current.low - previous_close),
    )


def compute_atr(bars: list[Bar], period: int = 14) -> float | None:
    """Wilder-style ATR from True Range values."""
    if len(bars) < 2:
        return None

    trs: list[float] = []
    for i in range(1, len(bars)):
        trs.append(true_range(bars[i], bars[i - 1].close))

    if len(trs) < period:
        return None

    atr = sum(trs[:period]) / period
    for tr in trs[period:]:
        atr = (atr * (period - 1) + tr) / period
    return atr


def _atr_bars(snapshot: MarketSnapshot, timeframe: str) -> list[Bar]:
    if snapshot.timeframe == timeframe and snapshot.bars:
        return snapshot.bars
    htf = snapshot.htf_bars or {}
    return htf.get(timeframe) or []


def _format_timeframe_label(timeframe: str) -> str:
    mapping = {
        "1m": "1m",
        "2m": "2m",
        "5m": "5m",
        "15m": "15m",
        "1H": "1H",
        "4H": "4H",
        "Daily": "Daily",
        "Weekly": "Weekly",
        "Monthly": "Monthly",
    }
    return mapping.get(timeframe, timeframe)


def _todays_range(snapshot: MarketSnapshot) -> float | None:
    if snapshot.session_high is None or snapshot.session_low is None:
        return None
    return max(snapshot.session_high - snapshot.session_low, 0.0)


def _expected_range(snapshot: MarketSnapshot, avg_daily_range: float | None) -> float | None:
    if snapshot.pdh is not None and snapshot.pdl is not None:
        prior = snapshot.pdh - snapshot.pdl
        if prior > 0:
            return prior
    if avg_daily_range and avg_daily_range > 0:
        return avg_daily_range
    return None


def _avg_daily_range(snapshot: MarketSnapshot, window: int = 30) -> float | None:
    daily = (snapshot.htf_bars or {}).get("Daily") or []
    if not daily:
        return None
    ranges = [max(b.high - b.low, 0.0) for b in daily[-window:]]
    if not ranges:
        return None
    return sum(ranges) / len(ranges)


def _classify_volatility(vs_30d_pct: float | None, range_completion_pct: float | None) -> VolatilityState:
    if range_completion_pct is not None and range_completion_pct >= 100:
        return VolatilityState.EXTREME
    if vs_30d_pct is not None and vs_30d_pct >= 25:
        return VolatilityState.EXTREME
    if range_completion_pct is not None and range_completion_pct >= 85:
        return VolatilityState.HIGH
    if vs_30d_pct is not None and vs_30d_pct >= 10:
        return VolatilityState.HIGH
    if vs_30d_pct is not None and vs_30d_pct <= -15:
        return VolatilityState.LOW
    return VolatilityState.NORMAL


class VolatilityEngine:
    """Compute volatility metrics from snapshot bars and session levels."""

    def analyze(
        self,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        timeframe: str | None = None,
    ) -> VolatilityResult:
        del meta
        tf = timeframe or snapshot.timeframe
        tf_label = _format_timeframe_label(tf)
        atr_bars = _atr_bars(snapshot, tf)
        atr = compute_atr(atr_bars, 14)
        todays_range = _todays_range(snapshot)
        avg_daily = _avg_daily_range(snapshot)
        expected = _expected_range(snapshot, avg_daily)

        range_completion: float | None = None
        if todays_range is not None and expected is not None and expected > 0:
            range_completion = todays_range / expected * 100.0

        vs_30d: float | None = None
        if todays_range is not None and avg_daily is not None and avg_daily > 0:
            vs_30d = (todays_range - avg_daily) / avg_daily * 100.0

        state = _classify_volatility(vs_30d, range_completion)

        return VolatilityResult(
            atr_14=round(atr, 2) if atr is not None else None,
            atr_timeframe=tf_label,
            todays_range=round(todays_range, 2) if todays_range is not None else None,
            range_completion_pct=round(range_completion, 0) if range_completion is not None else None,
            vs_30d_avg_pct=round(vs_30d, 0) if vs_30d is not None else None,
            volatility_state=state,
            expected_range=round(expected, 2) if expected is not None else None,
        )
