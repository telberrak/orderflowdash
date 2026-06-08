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
    """Section 2 — HTF Bias; every timeframe uses the live (current) candle only."""

    HTF_TIMEFRAMES = ("Daily", "4H", "1H", "15m", "5m")
    TF_WEIGHTS = {
        "Daily": 0.30,
        "4H": 0.25,
        "1H": 0.20,
        "15m": 0.15,
        "5m": 0.10,
    }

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
        if not bars:
            return Bias.NEUTRAL, 0.0, False
        return self._bias_from_current_candle(bars[-1], snapshot)

    def _bias_from_current_candle(
        self, current: Bar, snapshot: MarketSnapshot
    ) -> tuple[Bias, float, bool]:
        """Bias = current candle: close > open → Bullish, close < open → Bearish."""
        close = snapshot.current_price if snapshot.current_price > 0 else current.close
        cur_range = max(current.high - current.low, 1e-9)
        body = close - current.open
        strength = max(-100.0, min(100.0, (body / cur_range) * 100.0))

        if body > 0:
            return Bias.BULLISH, max(strength, 10.0), True
        if body < 0:
            return Bias.BEARISH, min(strength, -10.0), True
        return Bias.NEUTRAL, 0.0, True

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
