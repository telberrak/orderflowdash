"""Auction Map panel tests."""

from __future__ import annotations

from datetime import datetime, timezone

from orderflowdash.data.market_state import MarketSnapshot, Tick
from orderflowdash.engines.auction_levels_engine import AuctionLevelsEngine
from orderflowdash.models.instrument_metadata import InstrumentRegistry
from orderflowdash.ui.panels.auction import render_auction_panel


def _snapshot() -> MarketSnapshot:
    return MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5901.75,
        timestamp=datetime(2025, 6, 2, 14, 30, tzinfo=timezone.utc),
        pdh=5922.50,
        onh=5909.25,
        vah=5904.00,
        poc=5898.75,
        vwap=5901.50,
        val=5897.00,
        onl=5893.25,
        pdl=5885.25,
    )


def test_auction_panel_renders_levels_and_rail() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = _snapshot()
    auction = AuctionLevelsEngine().analyze(snap, meta)
    html = render_auction_panel(auction, snap, meta)

    assert "5901.75" in html
    assert "CURRENT PRICE" in html
    assert "INSIDE VALUE" in html
    assert "AT VWAP" in html
    assert "PDH" in html and "5922.50" in html
    assert "+20.75 pts (83t)" in html
    assert "-4.75 pts (19t)" in html
    assert "HIGHER PRICE" in html
    assert "LOWER PRICE" in html
    assert "rail-dot dot-red" in html
    assert "rail-flag" in html
    assert 'class="bear"' in html
    assert 'class="bull"' in html


def test_auction_panel_missing_levels_show_na() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = MarketSnapshot(symbol="ES", timeframe="5m", current_price=5900.0)
    auction = AuctionLevelsEngine().analyze(snap, meta)
    html = render_auction_panel(auction, snap, meta)

    assert "NaN" not in html
    assert html.count("N/A") >= 8


def test_auction_panel_uses_latest_trade_price() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = _snapshot()
    snap.recent_ticks = [
        Tick(datetime(2025, 6, 2, 14, 31, tzinfo=timezone.utc), 5905.00, 2.0, "buy")
    ]
    auction = AuctionLevelsEngine().analyze(snap, meta)
    html = render_auction_panel(auction, snap, meta)

    assert "5905.00" in html
    assert "+4.25 pts (17t)" in html
