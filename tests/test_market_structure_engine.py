"""Market structure / HTF bias engine tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from orderflowdash.data.market_state import Bar, Bias, MarketSnapshot
from orderflowdash.engines.market_structure_engine import MarketStructureEngine


def _bar(
    idx: int,
    *,
    open_: float,
    high: float,
    low: float,
    close: float,
) -> Bar:
    ts = datetime(2025, 6, 1, tzinfo=timezone.utc) + timedelta(hours=idx)
    return Bar(ts, open_, high, low, close, 1000.0)


def _uptrend_bars(start: float = 5900.0, count: int = 12) -> list[Bar]:
    bars: list[Bar] = []
    price = start
    for i in range(count):
        nxt = price + 2.0
        bars.append(_bar(i, open_=price, high=nxt + 0.5, low=price - 0.25, close=nxt))
        price = nxt
    return bars


def _downtrend_bars(start: float = 5920.0, count: int = 12) -> list[Bar]:
    bars: list[Bar] = []
    price = start
    for i in range(count):
        nxt = price - 2.0
        bars.append(_bar(i, open_=price, high=price + 0.25, low=nxt - 0.5, close=nxt))
        price = nxt
    return bars


def test_4h_current_candle_drives_bias() -> None:
    """4H bias follows the live candle (close vs open), not only prior bars."""
    engine = MarketStructureEngine()
    bars = _uptrend_bars(start=5850.0, count=12)
    prev = bars[-2]
    bars[-1] = _bar(
        11,
        open_=prev.close,
        high=prev.close + 1.0,
        low=prev.close - 4.0,
        close=prev.close - 2.0,
    )
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=bars[-1].close,
        htf_bars={"4H": bars, "Daily": _uptrend_bars(), "1H": bars, "15m": bars, "5m": bars},
    )
    result = engine.analyze(snap)
    four_h = next(r for r in result.timeframe_biases if r.timeframe == "4H")
    assert four_h.bias == Bias.BEARISH

    bars[-1] = _bar(
        11,
        open_=prev.close - 2.0,
        high=prev.close + 6.0,
        low=prev.close - 1.0,
        close=prev.close + 4.0,
    )
    snap.htf_bars["4H"] = bars
    snap.current_price = bars[-1].close
    result2 = engine.analyze(snap)
    four_h2 = next(r for r in result2.timeframe_biases if r.timeframe == "4H")
    assert four_h2.bias == Bias.BULLISH


def test_daily_bullish_with_bearish_intraday_timeframes() -> None:
    """Current day bullish while 4H/1H recent legs are bearish."""
    engine = MarketStructureEngine()
    daily_bars = _uptrend_bars(start=5800.0, count=10)
    # Last daily bar = bullish session day
    last = daily_bars[-1]
    daily_bars[-1] = _bar(
        9,
        open_=last.open,
        high=last.high + 5,
        low=last.low,
        close=last.close + 8,
    )

    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=daily_bars[-1].close,
        session_high=daily_bars[-1].high,
        session_low=daily_bars[-1].low,
        htf_bars={
            "Daily": daily_bars,
            "4H": _downtrend_bars(start=5950.0, count=12),
            "1H": _downtrend_bars(start=5940.0, count=12),
            "15m": _uptrend_bars(start=5890.0),
            "5m": _uptrend_bars(start=5910.0),
        },
    )

    result = engine.analyze(snap)
    by_tf = {row.timeframe: row for row in result.timeframe_biases}

    assert by_tf["Daily"].bias == Bias.BULLISH
    assert by_tf["4H"].bias == Bias.BEARISH
    assert by_tf["1H"].bias == Bias.BEARISH


def test_each_timeframe_uses_own_bars() -> None:
    engine = MarketStructureEngine()
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5910.0,
        bars=_uptrend_bars(),
        htf_bars={
            "Daily": _uptrend_bars(start=5800.0),
            "4H": _uptrend_bars(start=5850.0),
            "1H": _downtrend_bars(start=5930.0),
            "15m": _uptrend_bars(start=5890.0),
            "5m": _downtrend_bars(start=5925.0),
        },
    )
    # One live price: bearish 1H/5m and bullish 4H/Daily on their current candles
    snap.current_price = 5900.0

    result = engine.analyze(snap)
    by_tf = {row.timeframe: row for row in result.timeframe_biases}

    assert by_tf["Daily"].bias == Bias.BULLISH
    assert by_tf["4H"].bias == Bias.BULLISH
    assert by_tf["1H"].bias == Bias.BEARISH
    assert by_tf["5m"].bias == Bias.BEARISH


def test_missing_timeframe_data_shows_unavailable_not_fake_bias() -> None:
    engine = MarketStructureEngine()
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5910.0,
        htf_bars={"Daily": _uptrend_bars()},
    )

    result = engine.analyze(snap)
    daily = next(row for row in result.timeframe_biases if row.timeframe == "Daily")
    four_h = next(row for row in result.timeframe_biases if row.timeframe == "4H")

    assert daily.data_available is True
    assert four_h.data_available is False
    assert four_h.bias == Bias.NEUTRAL


def test_bias_score_weights_bullish_and_bearish_rows() -> None:
    engine = MarketStructureEngine()
    up = {
        tf: _uptrend_bars()
        for tf in ("Daily", "4H", "1H", "15m", "5m")
    }
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=up["Daily"][-1].close,
        htf_bars=up,
    )
    bullish = engine.analyze(snap).bias_score

    down = {tf: _downtrend_bars() for tf in ("Daily", "4H", "1H", "15m", "5m")}
    snap.htf_bars = down
    snap.current_price = down["Daily"][-1].close
    bearish = engine.analyze(snap).bias_score

    assert bullish is not None and bearish is not None
    assert bullish > bearish
    assert bearish < 50


def test_bias_score_none_when_no_timeframe_data() -> None:
    engine = MarketStructureEngine()
    snap = MarketSnapshot(symbol="ES", timeframe="5m", current_price=5910.0)

    result = engine.analyze(snap)

    assert result.bias_score is None
    assert all(not row.data_available for row in result.timeframe_biases)
