from __future__ import annotations

from dataclasses import dataclass, field

from orderflowdash.data.market_state import Bar, Bias, DayType, MarketSnapshot


@dataclass
class TimeframeBias:
    timeframe: str
    bias: Bias
    score: float  # -100 to +100 directional strength
    data_available: bool = True


@dataclass
class MarketStructureResult:
    timeframe_biases: list[TimeframeBias] = field(default_factory=list)
    bias_score: float | None = 50.0  # 0-100 bullish conviction; None if no TF data
    day_type: DayType = DayType.RANGE
    session_bias: str = "Neutral"
    summary: str = ""


class MarketStructureEngine:
    """Section 2 — HTF Bias, session context, day type detection."""

    HTF_TIMEFRAMES = ("Daily", "4H", "1H", "15m", "5m")
    TF_WEIGHTS = {
        "Daily": 0.30,
        "4H": 0.25,
        "1H": 0.20,
        "15m": 0.15,
        "5m": 0.10,
    }
    MIN_BARS = 5
    LOOKBACK = 30

    def analyze(self, snapshot: MarketSnapshot) -> MarketStructureResult:
        biases: list[TimeframeBias] = []

        for tf in self.HTF_TIMEFRAMES:
            bars = self._bars_for_timeframe(snapshot, tf)
            tf_bias, tf_score, available = self._bias_from_bars(bars, snapshot)
            biases.append(
                TimeframeBias(
                    timeframe=tf,
                    bias=tf_bias,
                    score=tf_score,
                    data_available=available,
                )
            )

        bias_score = self._weighted_bias_score(biases)

        day_type = self._detect_day_type(snapshot)
        session_bias = self._session_bias(snapshot)

        dominant = max(
            (b for b in biases if b.data_available),
            key=lambda b: abs(b.score),
            default=None,
        )
        summary = f"{session_bias} | {day_type.value}"
        if dominant:
            summary += f" | {dominant.timeframe}: {dominant.bias.value}"

        return MarketStructureResult(
            timeframe_biases=biases,
            bias_score=bias_score,
            day_type=day_type,
            session_bias=session_bias,
            summary=summary,
        )

    def _bars_for_timeframe(self, snapshot: MarketSnapshot, tf: str) -> list[Bar]:
        htf_bars = snapshot.htf_bars or {}
        return list(htf_bars.get(tf) or [])

    def _bias_from_bars(
        self, bars: list[Bar], snapshot: MarketSnapshot
    ) -> tuple[Bias, float, bool]:
        bars = bars[-self.LOOKBACK :] if bars else []
        if len(bars) < self.MIN_BARS:
            return Bias.NEUTRAL, 0.0, False

        closes = [b.close for b in bars]
        highs = [b.high for b in bars]
        lows = [b.low for b in bars]

        range_size = max(highs) - min(lows)
        if range_size <= 0:
            return Bias.NEUTRAL, 0.0, False

        trend = closes[-1] - closes[0]
        strength = max(-100.0, min(100.0, (trend / range_size) * 100.0))

        hh_hl = self._higher_highs_higher_lows(highs, lows)
        lh_ll = self._lower_highs_lower_lows(highs, lows)
        advancing_up = self._close_advancing_with_acceptance(bars, range_size, up=True)
        advancing_down = self._close_advancing_with_acceptance(bars, range_size, up=False)

        bull_signals = int(hh_hl) + int(strength > 20) + int(advancing_up)
        bear_signals = int(lh_ll) + int(strength < -20) + int(advancing_down)

        if bull_signals >= 2 and bear_signals >= 2:
            return Bias.NEUTRAL, strength, True

        recent_strength = self._recent_strength(closes, range_size)
        dominant_bull = hh_hl or strength > 15 or advancing_up
        dominant_bear = lh_ll or strength < -15 or advancing_down

        if dominant_bull and not dominant_bear:
            if strength > 15 and recent_strength < -10:
                return Bias.PULLBACK, strength, True
            if bull_signals >= 1:
                return Bias.BULLISH, max(strength, 25.0), True

        if dominant_bear and not dominant_bull:
            if strength < -15 and recent_strength > 10:
                return Bias.PULLBACK, strength, True
            if bear_signals >= 1:
                return Bias.BEARISH, min(strength, -25.0), True

        if self._is_balance(bars, closes, highs, lows, strength, snapshot.vwap):
            return Bias.BALANCE, strength, True

        if abs(strength) < 15:
            return Bias.BALANCE, strength, True

        return Bias.NEUTRAL, strength, True

    def _higher_highs_higher_lows(self, highs: list[float], lows: list[float]) -> bool:
        mid = max(1, len(highs) // 2)
        early_high = max(highs[:mid])
        late_high = max(highs[mid:])
        early_low = min(lows[:mid])
        late_low = min(lows[mid:])
        return late_high > early_high and late_low > early_low

    def _lower_highs_lower_lows(self, highs: list[float], lows: list[float]) -> bool:
        mid = max(1, len(highs) // 2)
        early_high = max(highs[:mid])
        late_high = max(highs[mid:])
        early_low = min(lows[:mid])
        late_low = min(lows[mid:])
        return late_high < early_high and late_low < early_low

    def _close_advancing_with_acceptance(
        self, bars: list[Bar], range_size: float, *, up: bool
    ) -> bool:
        closes = [b.close for b in bars]
        lows = [b.low for b in bars]
        highs = [b.high for b in bars]
        position = (closes[-1] - min(lows)) / range_size
        trend = closes[-1] - closes[0]

        if up:
            if position < 0.60 or trend <= 0:
                return False
        else:
            if position > 0.40 or trend >= 0:
                return False

        recent = closes[-min(4, len(closes)) :]
        if len(recent) < 3:
            return False
        if up:
            return recent[-1] >= recent[0] and sum(1 for i in range(1, len(recent)) if recent[i] >= recent[i - 1]) >= 2
        return recent[-1] <= recent[0] and sum(1 for i in range(1, len(recent)) if recent[i] <= recent[i - 1]) >= 2

    def _recent_strength(self, closes: list[float], range_size: float) -> float:
        span = min(5, len(closes) - 1)
        if span <= 0:
            return 0.0
        recent_trend = closes[-1] - closes[-1 - span]
        return (recent_trend / range_size) * 100.0

    def _is_balance(
        self,
        bars: list[Bar],
        closes: list[float],
        highs: list[float],
        lows: list[float],
        strength: float,
        vwap: float | None,
    ) -> bool:
        if abs(strength) < 12:
            return True

        mid = max(1, len(bars) // 2)
        early_high = max(highs[:mid])
        early_low = min(lows[:mid])
        late_high = max(highs[mid:])
        late_low = min(lows[mid:])
        overlap = max(0.0, min(early_high, late_high) - max(early_low, late_low))
        union = max(early_high, late_high) - min(early_low, late_low)
        if union > 0 and overlap / union >= 0.55 and abs(strength) < 22:
            return True

        if vwap is not None and len(closes) >= 4:
            crosses = sum(
                1
                for i in range(1, len(closes))
                if (closes[i - 1] - vwap) * (closes[i] - vwap) < 0
            )
            if crosses >= 2 and abs(strength) < 18:
                return True

        return False

    def _bias_signed(self, bias: Bias, score: float) -> float:
        magnitude = min(abs(score), 100.0) / 100.0
        if bias == Bias.BULLISH:
            return magnitude
        if bias == Bias.BEARISH:
            return -magnitude
        return 0.0

    def _weighted_bias_score(self, biases: list[TimeframeBias]) -> float | None:
        available = [b for b in biases if b.data_available]
        if not available:
            return None

        total_weight = sum(self.TF_WEIGHTS[b.timeframe] for b in available)
        if total_weight <= 0:
            return None

        signed = 0.0
        for row in available:
            weight = self.TF_WEIGHTS[row.timeframe] / total_weight
            signed += weight * self._bias_signed(row.bias, row.score)

        return round(max(0.0, min(100.0, 50.0 + signed * 50.0)), 1)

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
