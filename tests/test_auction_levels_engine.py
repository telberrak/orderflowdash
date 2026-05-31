"""Auction levels engine tests."""

from __future__ import annotations

from datetime import datetime, timezone

from orderflowdash.data.market_state import MarketSnapshot, Tick, ValuePosition, VwapPosition
from orderflowdash.engines.auction_levels_engine import AuctionLevelsEngine
from orderflowdash.models.instrument_metadata import InstrumentRegistry


def _snapshot(**overrides) -> MarketSnapshot:
    base = dict(
        symbol="ES",
        timeframe="5m",
        current_price=5901.75,
        pdh=5922.50,
        onh=5909.25,
        vah=5904.00,
        poc=5898.75,
        vwap=5901.50,
        val=5897.00,
        onl=5893.25,
        pdl=5885.25,
    )
    base.update(overrides)
    return MarketSnapshot(**base)


def test_distance_points_and_ticks() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    result = AuctionLevelsEngine().analyze(_snapshot(), meta)

    pdh = next(lv for lv in result.levels if lv.label == "PDH")
    val = next(lv for lv in result.levels if lv.label == "VAL")

    assert pdh.distance_points == 5922.50 - 5901.75
    assert pdh.distance_ticks == 83
    assert val.distance_points == 5897.00 - 5901.75
    assert val.distance_ticks == 19


def test_value_and_vwap_context() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    result = AuctionLevelsEngine().analyze(_snapshot(), meta)

    assert result.value_position == ValuePosition.INSIDE_VALUE
    assert result.vwap_position == VwapPosition.AT_VWAP


def test_latest_trade_price_used_for_current_price() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    tick = Tick(datetime(2025, 6, 2, 14, 30, tzinfo=timezone.utc), 5905.0, 1.0, "buy")
    result = AuctionLevelsEngine().analyze(
        _snapshot(current_price=5901.75, recent_ticks=[tick]),
        meta,
    )

    assert result.current_price == 5905.0
    onh = next(lv for lv in result.levels if lv.label == "ONH")
    assert onh.distance_points == 5909.25 - 5905.0


def test_above_value_and_above_vwap() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    result = AuctionLevelsEngine().analyze(_snapshot(current_price=5910.0, vwap=5900.0), meta)

    assert result.value_position == ValuePosition.ABOVE_VALUE
    assert result.vwap_position == VwapPosition.ABOVE_VWAP
