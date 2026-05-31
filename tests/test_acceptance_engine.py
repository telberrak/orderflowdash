"""Acceptance engine tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from orderflowdash.data.market_state import Bar, MarketSnapshot
from orderflowdash.engines.acceptance_engine import AcceptanceEngine
from orderflowdash.models.instrument_metadata import InstrumentRegistry


def _bar(
    idx: int,
    *,
    open_: float,
    high: float,
    low: float,
    close: float,
) -> Bar:
    ts = datetime(2025, 6, 2, 14, 0, tzinfo=timezone.utc) + timedelta(minutes=5 * idx)
    return Bar(ts, open_, high, low, close, 1000.0)


def test_above_vwap_requires_three_candle_hold() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    vwap = 5900.0
    bars = [
        _bar(0, open_=5899.0, high=5901.0, low=5898.0, close=5900.5),
        _bar(1, open_=5900.5, high=5902.0, low=5900.0, close=5901.0),
        _bar(2, open_=5901.0, high=5903.0, low=5900.5, close=5902.0),
    ]
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5902.0,
        vwap=vwap,
        bars=bars,
    )
    result = AcceptanceEngine().analyze(snap, meta)
    vwap_row = next(row for row in result.levels if row.label == "ABOVE VWAP")
    assert vwap_row.status == "ACCEPTED"


def test_above_vwap_single_tick_above_is_not_accepted() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    vwap = 5900.0
    bars = [
        _bar(0, open_=5898.0, high=5899.0, low=5897.0, close=5898.5),
        _bar(1, open_=5898.5, high=5901.0, low=5898.0, close=5900.5),
    ]
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5900.5,
        vwap=vwap,
        bars=bars,
    )
    result = AcceptanceEngine().analyze(snap, meta)
    vwap_row = next(row for row in result.levels if row.label == "ABOVE VWAP")
    assert vwap_row.status == "TESTING"


def test_vwap_rejected_after_break_and_close_below() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    vwap = 5900.0
    bars = [
        _bar(0, open_=5899.0, high=5901.0, low=5898.0, close=5899.5),
        _bar(1, open_=5899.5, high=5902.0, low=5899.0, close=5901.5),
        _bar(2, open_=5901.5, high=5901.5, low=5898.0, close=5899.0),
    ]
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5899.0,
        vwap=vwap,
        bars=bars,
    )
    result = AcceptanceEngine().analyze(snap, meta)
    vwap_row = next(row for row in result.levels if row.label == "ABOVE VWAP")
    assert vwap_row.status == "REJECTED"
    assert result.rejection_level == "VWAP"


def test_failed_auction_only_after_failed_breakout() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    bars = [
        _bar(0, open_=5903.0, high=5904.0, low=5902.0, close=5903.5),
        _bar(1, open_=5903.5, high=5910.0, low=5903.0, close=5909.0),
        _bar(2, open_=5909.0, high=5909.5, low=5903.0, close=5904.0),
    ]
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5904.0,
        vwap=5900.0,
        vah=5908.0,
        val=5896.0,
        onh=5910.0,
        bars=bars,
    )
    result = AcceptanceEngine().analyze(snap, meta)
    assert result.failed_auction == "YES"

    snap.bars = [
        _bar(0, open_=5898.0, high=5899.0, low=5897.0, close=5898.5),
        _bar(1, open_=5898.5, high=5899.5, low=5898.0, close=5899.0),
    ]
    result = AcceptanceEngine().analyze(snap, meta)
    assert result.failed_auction == "NONE"


def test_missing_level_shows_na() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = MarketSnapshot(symbol="ES", timeframe="5m", current_price=5900.0, bars=[])
    result = AcceptanceEngine().analyze(snap, meta)
    assert all(row.status == "N/A" for row in result.levels)
