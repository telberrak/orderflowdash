from __future__ import annotations

from dataclasses import dataclass, field

from orderflowdash.data.market_state import Bias, DayType, MarketSnapshot


@dataclass
class TimeframeBias:
    timeframe: str
    bias: Bias
    score: float  # -100 to +100


@dataclass
class MarketStructureResult:
    timeframe_biases: list[TimeframeBias] = field(default_factory=list)
    bias_score: float = 50.0  # 0-100 bullish conviction
    day_type: DayType = DayType.RANGE
    session_bias: str = "Neutral"
    summary: str = ""


class MarketStructureEngine:
    """Section 2 — HTF Bias, session context, day type detection."""

    HTF_TIMEFRAMES = ("Daily", "4H", "1H", "15m", "5m")
    TF_WEIGHTS = {"Daily": 1.5, "4H": 1.2, "1H": 1.0, "15m": 0.8, "5m": 0.6}

    def analyze(self, snapshot: MarketSnapshot) -> MarketStructureResult:
        biases: list[TimeframeBias] = []
        scores: list[float] = []

        for tf in self.HTF_TIMEFRAMES:
            bars = self._bars_for_timeframe(snapshot, tf)
            tf_bias, tf_score = self._bias_from_bars(bars)
            biases.append(TimeframeBias(timeframe=tf, bias=tf_bias, score=tf_score))
            weight = self.TF_WEIGHTS.get(tf, 1.0)
            scores.append((tf_score + 100) / 2 * weight)

        total_weight = sum(self.TF_WEIGHTS.get(tf.timeframe, 1.0) for tf in biases)
        bias_score = sum(scores) / max(total_weight, 1)

        day_type = self._detect_day_type(snapshot)
        session_bias = self._session_bias(snapshot)

        dominant = max(biases, key=lambda b: abs(b.score), default=biases[0] if biases else None)
        summary = f"{session_bias} | {day_type.value}"
        if dominant:
            summary += f" | {dominant.timeframe}: {dominant.bias.value}"

        return MarketStructureResult(
            timeframe_biases=biases,
            bias_score=round(bias_score, 1),
            day_type=day_type,
            session_bias=session_bias,
            summary=summary,
        )

    def _bars_for_timeframe(self, snapshot: MarketSnapshot, tf: str) -> list:
        htf_bars = getattr(snapshot, "htf_bars", None) or {}
        if htf_bars and tf in htf_bars:
            return htf_bars[tf]
        return snapshot.bars

    def _bias_from_bars(self, bars: list) -> tuple[Bias, float]:
        bars = bars[-30:] if bars else []
        if len(bars) < 3:
            return Bias.NEUTRAL, 0.0

        closes = [b.close for b in bars]
        highs = [b.high for b in bars]
        lows = [b.low for b in bars]

        trend = closes[-1] - closes[0]
        range_size = max(highs) - min(lows)
        if range_size <= 0:
            return Bias.NEUTRAL, 0.0

        strength = (trend / range_size) * 100
        strength = max(-100, min(100, strength))

        if strength > 25:
            return Bias.BULLISH, strength
        if strength < -25:
            return Bias.BEARISH, strength
        if abs(strength) < 10:
            return Bias.BALANCE, strength
        return Bias.PULLBACK, strength

    def _detect_day_type(self, snapshot: MarketSnapshot) -> DayType:
        if self._is_double_distribution(snapshot):
            return DayType.DOUBLE_DISTRIBUTION

        bars = snapshot.bars
        if len(bars) < 5:
            return DayType.RANGE

        session_range = (snapshot.session_high or bars[-1].high) - (
            snapshot.session_low or bars[-1].low
        )
        if session_range <= 0:
            return DayType.RANGE

        open_p = bars[0].open
        close_p = bars[-1].close
        move = close_p - open_p
        move_pct = abs(move) / session_range

        if move_pct > 0.65 and move > 0:
            return DayType.TREND_UP
        if move_pct > 0.65 and move < 0:
            return DayType.TREND_DOWN
        if move_pct < 0.25:
            return DayType.BALANCE

        pdh, pdl = snapshot.pdh, snapshot.pdl
        if pdh and pdl and snapshot.session_high and snapshot.session_low:
            if snapshot.session_high <= pdh and snapshot.session_low >= pdl:
                return DayType.INSIDE
            if snapshot.session_high > pdh and close_p < pdh:
                return DayType.FAILED_BREAKOUT

        return DayType.RANGE

    def _is_double_distribution(self, snapshot: MarketSnapshot) -> bool:
        hvns = sorted(getattr(snapshot, "hvn_levels", []) or [])
        lvns = sorted(getattr(snapshot, "lvn_levels", []) or [])
        if len(hvns) < 2 or not lvns:
            return False

        low_hvn, high_hvn = hvns[0], hvns[-1]
        if high_hvn <= low_hvn:
            return False

        between = [lvn for lvn in lvns if low_hvn < lvn < high_hvn]
        if not between:
            return False

        separation = high_hvn - low_hvn
        session_range = (snapshot.session_high or high_hvn) - (snapshot.session_low or low_hvn)
        if session_range <= 0:
            return False

        return separation >= session_range * 0.25

    def _session_bias(self, snapshot: MarketSnapshot) -> str:
        if snapshot.vwap is None:
            return "Neutral"
        if snapshot.current_price > snapshot.vwap:
            return "Bullish Session"
        if snapshot.current_price < snapshot.vwap:
            return "Bearish Session"
        return "Neutral Session"
