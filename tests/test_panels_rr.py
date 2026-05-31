"""Risk / Reward Calculator panel tests."""

from __future__ import annotations

from dataclasses import dataclass

from orderflowdash.models.trade_decision import TradePlan
from orderflowdash.ui.panels.risk_reward import render_rr_panel


@dataclass
class _RR:
    plan: TradePlan
    direction: str
    valid: bool
    summary: str
    status: str = "INVALID"


def _long() -> _RR:
    return _RR(
        plan=TradePlan(
            entry_zone=(5901.25, 5902.25),
            stop=5898.25,
            target_1=5909.25,
            target_2=5922.50,
            risk_points=3.0,
            reward_points=7.0,
            rr_ratio=2.3,
        ),
        direction="long",
        valid=True,
        summary="LONG RR 2.3:1",
        status="VALID",
    )


def _short() -> _RR:
    return _RR(
        plan=TradePlan(
            entry_zone=(5897.75, 5898.75),
            stop=5902.75,
            target_1=5893.25,
            target_2=5885.25,
            risk_points=4.25,
            reward_points=4.5,
            rr_ratio=1.1,
        ),
        direction="short",
        valid=False,
        summary="SHORT RR 1.1:1",
        status="INVALID",
    )


def test_rr_panel_renders_long_and_short_columns() -> None:
    html = render_rr_panel(_long(), _short())

    assert "rr-panel" in html
    assert "LONG SETUP" in html and "SHORT SETUP" in html
    assert "5901.25 - 5902.25" in html
    assert "5898.75 - 5897.75" in html
    assert "5898.25 (3.0 pts)" in html
    assert "5909.25 (7.0 pts)" in html
    assert "5922.50" in html
    assert "2.3 : 1" in html
    assert "1.1 : 1" in html


def test_rr_panel_renders_validity_status() -> None:
    valid = _long()
    marginal = _RR(
        plan=TradePlan(
            entry_zone=(5897.75, 5898.75),
            stop=5902.75,
            target_1=5893.25,
            target_2=5885.25,
            risk_points=4.25,
            reward_points=4.5,
            rr_ratio=1.6,
        ),
        direction="short",
        valid=False,
        summary="SHORT MARGINAL",
        status="MARGINAL",
    )
    html = render_rr_panel(valid, marginal)

    assert "VALID" in html
    assert "MARGINAL" in html


def test_rr_panel_shows_empty_plan_as_nan() -> None:
    empty = _RR(plan=TradePlan(), direction="none", valid=False, summary="")
    html = render_rr_panel(empty, empty)

    assert html.count("NaN") >= 8
