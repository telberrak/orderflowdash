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
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5910.0,
        htf_bars={
            "Daily": _uptrend_bars(),
            "4H": _uptrend_bars(),
            "1H": _uptrend_bars(),
            "15m": _uptrend_bars(),
            "5m": _uptrend_bars(),
        },
    )
    bullish = engine.analyze(snap).bias_score

    snap.htf_bars = {tf: _downtrend_bars() for tf in ("Daily", "4H", "1H", "15m", "5m")}
    bearish = engine.analyze(snap).bias_score

    assert bullish is not None and bearish is not None
    assert bullish > 55
    assert bearish < 45
    assert bullish > bearish


def test_bias_score_none_when_no_timeframe_data() -> None:
    engine = MarketStructureEngine()
    snap = MarketSnapshot(symbol="ES", timeframe="5m", current_price=5910.0)

    result = engine.analyze(snap)

    assert result.bias_score is None
    assert all(not row.data_available for row in result.timeframe_biases)
