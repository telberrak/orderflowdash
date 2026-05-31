"""Liquidity Pool panel tests."""

from __future__ import annotations

from orderflowdash.data.market_state import MarketSnapshot
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.models.liquidity_level import LiquidityLevel, LiquiditySide
from orderflowdash.ui.panels.liquidity import render_liquidity_panel, _display_label


def _level(
    price: float,
    label: str,
    side: LiquiditySide,
    dist: float,
    ticks: int,
) -> LiquidityLevel:
    return LiquidityLevel(
        price=price,
        label=label,
        side=side,
        strength=80.0,
        distance_points=dist,
        distance_ticks=ticks,
    )


def _liquidity() -> LiquidityResult:
    upside = [
        _level(5922.50, "PDH", LiquiditySide.UPSIDE, 20.75, 83),
        _level(5915.00, "Equal Highs", LiquiditySide.UPSIDE, 13.25, 53),
        _level(5909.25, "ONH", LiquiditySide.UPSIDE, 7.50, 30),
        _level(5905.00, "Session High", LiquiditySide.UPSIDE, 3.25, 13),
    ]
    downside = [
        _level(5901.50, "VWAP", LiquiditySide.DOWNSIDE, 0.25, 1),
        _level(5897.00, "VAL", LiquiditySide.DOWNSIDE, 4.75, 19),
        _level(5893.25, "ONL", LiquiditySide.DOWNSIDE, 8.50, 34),
        _level(5885.25, "PDL", LiquiditySide.DOWNSIDE, 16.50, 66),
    ]
    return LiquidityResult(
        upside=upside,
        downside=downside,
        nearest_upside=upside[3],
        nearest_downside=downside[0],
        summary="test",
    )


def _snapshot() -> MarketSnapshot:
    return MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5901.75,
        vah=5904.00,
        val=5897.00,
        session_high=5905.00,
    )


def test_liquidity_panel_renders_sections() -> None:
    html = render_liquidity_panel(_liquidity(), _snapshot())

    assert "liq-panel" in html
    assert "UPSIDE LIQUIDITY" in html
    assert "DOWNSIDE LIQUIDITY" in html
    assert "5922.50" in html and "PDH" in html
    assert "20.75 pts (83t)" in html
    assert "EQ HIGH" in html
    assert "VAH EXT" in html
    assert "VWAP" in html
    assert "0.25 pts (1t)" in html


def test_display_label_maps_session_high_to_vah_ext() -> None:
    level = _level(5905.0, "Session High", LiquiditySide.UPSIDE, 3.25, 13)
    assert _display_label(level, _snapshot()) == "VAH EXT"
