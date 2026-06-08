"""Behaviour / Effort vs Result panel tests."""

from __future__ import annotations

from orderflowdash.data.market_state import AcceptanceState, BehaviourState, MarketSnapshot
from orderflowdash.engines.absorption_exhaustion_engine import BehaviourResult
from orderflowdash.ui.panels.behaviour import render_behaviour_panel


def _behaviour(
    *,
    dominant_side: str = "buyers",
    result_score: float = 42.0,
) -> BehaviourResult:
    return BehaviourResult(
        behaviour=BehaviourState.NEUTRAL,
        acceptance=AcceptanceState.NONE,
        effort=0.84,
        result=abs(result_score) / 100,
        summary="Neutral",
        initiative_score=35.0,
        dominant_side=dominant_side,
        result_score=result_score,
        result_quality="Neutral",
    )


def _snapshot() -> MarketSnapshot:
    return MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5900.0,
        delta=500.0,
        trade_count=3482,
    )


def test_behaviour_panel_renders_effort_bars() -> None:
    html = render_behaviour_panel(_behaviour(), _snapshot())

    assert "beh-panel" in html
    assert "BUYER EFFORT" in html and "84.0%" in html
    assert "PRICE RESULT" in html and "+42%" in html
    assert "seg-bull" in html
    assert "CURRENT BEHAVIOUR" in html


def test_behaviour_panel_renders_status_rows() -> None:
    html = render_behaviour_panel(_behaviour(), _snapshot())

    assert "INITIATIVE BUYING" in html and "NONE" in html
    assert "INITIATIVE SELLING" in html
    assert "BEHAVIOUR" in html and "NEUTRAL" in html
    assert "EXHAUSTION" in html and "LOW" in html
    assert "RESULT QUALITY" in html and "NEUTRAL" in html


def test_behaviour_panel_seller_effort_label() -> None:
    snap = MarketSnapshot(symbol="ES", timeframe="5m", current_price=5900.0, delta=-100.0)
    html = render_behaviour_panel(_behaviour(dominant_side="sellers"), snap)

    assert "SELLER EFFORT" in html


def test_behaviour_panel_negative_result_shows_bear_bar() -> None:
    html = render_behaviour_panel(_behaviour(dominant_side="sellers", result_score=-35.0), _snapshot())

    assert "-35%" in html
    assert "seg-bear" in html
