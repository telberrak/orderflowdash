"""Trade Quality Score panel tests."""

from __future__ import annotations

from orderflowdash.data.market_state import (
    AcceptanceState,
    BehaviourState,
    ControlState,
    ValuePosition,
    VwapPosition,
)
from orderflowdash.engines.absorption_exhaustion_engine import BehaviourResult
from orderflowdash.engines.auction_levels_engine import AuctionMapResult
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.engines.market_structure_engine import MarketStructureResult
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.engines.pipeline import AnalysisBundle
from orderflowdash.engines.risk_reward_engine import RiskRewardResult
from orderflowdash.models.liquidity_level import LiquidityLevel, LiquiditySide
from orderflowdash.models.trade_decision import Decision, TradeDecision, TradePlan
from orderflowdash.ui.panels.trade_quality import (
    compute_quality_scores,
    render_trade_quality_panel,
    total_score_from_components,
)


def _bundle() -> AnalysisBundle:
    return AnalysisBundle(
        auction=AuctionMapResult(
            current_price=5901.75,
            levels=[],
            value_position=ValuePosition.ABOVE_VALUE,
            vwap_position=VwapPosition.ABOVE_VWAP,
            nearest_support=None,
            nearest_resistance=None,
            summary="",
        ),
        structure=MarketStructureResult(bias_score=58.0),
        orderflow=OrderFlowMetrics(
            buy_volume=1000,
            sell_volume=500,
            delta=500,
            cumulative_delta=1000,
            trade_count=100,
            avg_trade_size=5.0,
            buyer_control_pct=66.0,
            seller_control_pct=34.0,
            control_state=ControlState.WEAK_BUYERS,
            control_score=60.0,
            summary="",
        ),
        behaviour=BehaviourResult(
            behaviour=BehaviourState.INITIATIVE_BUYING,
            acceptance=AcceptanceState.NONE,
            effort=0.7,
            result=0.5,
            summary="",
            initiative_score=40.0,
        ),
        liquidity=LiquidityResult(
            upside=[],
            downside=[],
            nearest_upside=LiquidityLevel(
                price=5909.0,
                label="ONH",
                side=LiquiditySide.UPSIDE,
                strength=80,
                distance_points=7.25,
                distance_ticks=29,
            ),
            nearest_downside=None,
            summary="",
        ),
        rr_long=RiskRewardResult(
            plan=TradePlan(rr_ratio=2.3),
            direction="long",
            valid=True,
            summary="",
        ),
        rr_short=RiskRewardResult(plan=TradePlan(), direction="short", valid=False, summary=""),
        decision=TradeDecision(
            decision=Decision.LONG,
            confidence=76.0,
            long_score=76.0,
            short_score=30.0,
        ),
    )


def test_total_score_from_components_user_example() -> None:
    assert total_score_from_components(8, 8, 4, 10, 8) == 76


def test_compute_quality_scores_total_is_sum_times_two() -> None:
    scores, total = compute_quality_scores(_bundle())
    assert len(scores) == 5
    assert all(0 <= v <= 10 for v in scores.values())
    assert total == total_score_from_components(
        scores["LOCATION"],
        scores["CONTROL"],
        scores["BEHAVIOUR"],
        scores["LIQUIDITY"],
        scores["RISK / REWARD"],
    )


def test_trade_quality_panel_total_matches_displayed_components() -> None:
    html = render_trade_quality_panel(_bundle())
    import re

    component_scores = [int(v) for v in re.findall(r"tq-score\">(\d+) / 10", html)]
    total = int(re.search(r"tq-total-val\">(\d+) / 100", html).group(1))  # type: ignore[union-attr]
    assert len(component_scores) == 5
    assert total == sum(component_scores) * 2


def test_trade_quality_panel_renders_metrics_and_total() -> None:
    html = render_trade_quality_panel(_bundle())

    assert "tq-panel" in html
    assert "LOCATION" in html
    assert "CONTROL" in html
    assert "BEHAVIOUR" in html
    assert "LIQUIDITY" in html
    assert "RISK / REWARD" in html
    assert "TOTAL SCORE" in html
    assert "/ 10" in html
    assert "/ 100" in html
    assert "seg-bar" in html
