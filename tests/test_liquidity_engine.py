"""Liquidity engine tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from orderflowdash.data.market_state import Bar, MarketSnapshot, Tick
from orderflowdash.engines.liquidity_engine import LiquidityEngine
from orderflowdash.models.instrument_metadata import InstrumentRegistry
from orderflowdash.models.liquidity_level import LiquiditySide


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


def _snapshot(**kwargs) -> MarketSnapshot:
    defaults = {
        "symbol": "ES",
        "timeframe": "5m",
        "current_price": 5900.0,
    }
    defaults.update(kwargs)
    return MarketSnapshot(**defaults)


def test_uses_latest_tick_price_for_classification() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = _snapshot(
        current_price=5900.0,
        pdh=5905.0,
        recent_ticks=[Tick(datetime.now(timezone.utc), 5902.0, 1.0, "buy")],
    )
    result = LiquidityEngine().analyze(snap, meta)
    assert all(level.price > 5902.0 for level in result.upside)
    pdh = next(level for level in result.upside if level.label == "PDH")
    assert pdh.distance_points == 3.0
    assert pdh.distance_ticks == meta.ticks_from_points(3.0)


def test_side_classification_and_distance() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    price = 5900.0
    snap = _snapshot(
        current_price=price,
        pdh=5910.0,
        pdl=5890.0,
        vwap=5900.0,
    )
    result = LiquidityEngine().analyze(snap, meta)

    assert all(level.side == LiquiditySide.UPSIDE for level in result.upside)
    assert all(level.side == LiquiditySide.DOWNSIDE for level in result.downside)
    assert all(level.price > price for level in result.upside)
    assert all(level.price < price for level in result.downside)

    pdh = next(level for level in result.upside if level.label == "PDH")
    pdl = next(level for level in result.downside if level.label == "PDL")
    assert pdh.distance_points == 10.0
    assert pdl.distance_points == 10.0
    assert pdh.distance_ticks == meta.ticks_from_points(10.0)
    assert pdl.distance_ticks == meta.ticks_from_points(10.0)


def test_vwap_at_current_price_is_excluded() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = _snapshot(current_price=5900.0, vwap=5900.0, pdh=5910.0)
    result = LiquidityEngine().analyze(snap, meta)
    labels = [level.label for level in result.upside + result.downside]
    assert "VWAP" not in labels


def test_sorted_nearest_first() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = _snapshot(
        current_price=5900.0,
        pdh=5920.0,
        onh=5905.0,
        vah=5910.0,
        session_high=5908.0,
    )
    result = LiquidityEngine().analyze(snap, meta)
    distances = [level.distance_points for level in result.upside]
    assert distances == sorted(distances)


def test_merges_duplicates_within_two_ticks() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    tick = meta.tick_size
    snap = _snapshot(
        current_price=5900.0,
        onh=5905.0,
        vah=5905.0 + tick,
        session_high=5905.0 + tick * 0.5,
    )
    result = LiquidityEngine().analyze(snap, meta)
    onh_cluster = [level for level in result.upside if level.label in ("ONH", "VAH", "Session High")]
    assert len(onh_cluster) == 1


def test_max_four_levels_per_side() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = _snapshot(
        current_price=5900.0,
        pdh=5920.0,
        onh=5918.0,
        vah=5916.0,
        session_high=5914.0,
        poc=5912.0,
        pdl=5880.0,
        onl=5882.0,
        val=5884.0,
        session_low=5886.0,
    )
    result = LiquidityEngine().analyze(snap, meta)
    assert len(result.upside) <= 4
    assert len(result.downside) <= 4


def test_missing_levels_are_skipped() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = _snapshot(current_price=5900.0, pdh=5910.0)
    result = LiquidityEngine().analyze(snap, meta)
    labels = {level.label for level in result.upside + result.downside}
    assert "PDL" not in labels
    assert "ONH" not in labels


def test_includes_swing_equal_hvn_round_sources() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    bars = [
        _bar(0, open_=5898.0, high=5899.0, low=5897.0, close=5898.5),
        _bar(1, open_=5898.5, high=5900.0, low=5898.0, close=5899.5),
        _bar(2, open_=5899.5, high=5906.0, low=5899.0, close=5905.0),
        _bar(3, open_=5905.0, high=5902.0, low=5900.0, close=5901.5),
        _bar(4, open_=5901.5, high=5903.0, low=5901.0, close=5902.5),
    ]
    snap = _snapshot(
        current_price=5900.0,
        pdh=5925.0,
        bars=bars,
        hvn_levels=[5915.0],
        lvn_levels=[5885.0],
    )
    result = LiquidityEngine().analyze(snap, meta)
    labels = {level.label for level in result.upside + result.downside}
    assert "HVN" in labels
    assert "LVN" in labels
    assert "Swing High" in labels or "Swing Low" in labels


def test_nearest_pointers_match_first_sorted_level() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = _snapshot(current_price=5900.0, onh=5904.0, pdh=5920.0)
    result = LiquidityEngine().analyze(snap, meta)
    if result.upside:
        assert result.nearest_upside == result.upside[0]
    if result.downside:
        assert result.nearest_downside == result.downside[0]
