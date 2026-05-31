"""Scores panel tests."""

from __future__ import annotations

from orderflowdash.models.trade_decision import Decision, TradeDecision
from orderflowdash.ui.panels.scores import edge_label, render_scores_panel


def test_scores_panel_renders_rows_and_edge() -> None:
    decision = TradeDecision(
        decision=Decision.LONG,
        confidence=72.0,
        long_score=72.0,
        short_score=21.0,
        wait_score=58.0,
    )
    html = render_scores_panel(decision)

    assert "scores-panel" in html
    assert "LONG SCORE" in html and "72 / 100" in html
    assert "SHORT SCORE" in html and "21 / 100" in html
    assert "WAIT SCORE" in html and "58 / 100" in html
    assert "EDGE" in html
    assert edge_label(decision) == ("LONG", "bull")


def test_scores_panel_wait_edge() -> None:
    decision = TradeDecision(
        decision=Decision.WAIT,
        confidence=72.0,
        long_score=55.0,
        short_score=52.0,
        wait_score=78.0,
    )
    html = render_scores_panel(decision)

    assert "WAIT SCORE" in html
    assert "78 / 100" in html
    assert "scores-edge-val amber" in html
    assert edge_label(decision) == ("WAIT", "amber")
