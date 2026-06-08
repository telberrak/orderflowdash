"""Reversal & Continuation Probability panel and engine tests."""

from __future__ import annotations

from datetime import datetime, timezone

from orderflowdash.data.market_state import (
    AcceptanceState,
    Bar,
    BehaviourState,
    ControlState,
    DayType,
    MarketSnapshot,
    ValuePosition,
    VwapPosition,
)
from orderflowdash.engines.absorption_exhaustion_engine import BehaviourResult
from orderflowdash.engines.auction_levels_engine import AuctionMapResult
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.engines.market_structure_engine import MarketStructureResult
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.engines.reversal_continuation_engine import (
    PRIMARY_LABELS,
    ReversalContinuationEngine,
)
from orderflowdash.engines.risk_reward_engine import RiskRewardResult
from orderflowdash.models.instrument_metadata import InstrumentRegistry
from orderflowdash.models.liquidity_level import LiquidityLevel, LiquiditySide
from orderflowdash.models.trade_decision import TradePlan
from orderflowdash.ui.panels.reversal_probability import render_reversal_panel


def _bars() -> list[Bar]:
    return [
        Bar(
            datetime(2025, 6, 2, 14, 0, tzinfo=timezone.utc),
            5900.0,
            5910.0,
            5899.0,
            5908.0,
            1200.0,
            buy_volume=900.0,
            sell_volume=300.0,
        ),
        Bar(
            datetime(2025, 6, 2, 14, 5, tzinfo=timezone.utc),
            5908.0,
            5912.0,
            5906.0,
            5909.5,
            1000.0,
            buy_volume=200.0,
            sell_volume=800.0,
        ),
        Bar(
            datetime(2025, 6, 2, 14, 10, tzinfo=timezone.utc),
            5909.5,
            5911.0,
            5907.0,
            5908.5,
            900.0,
            buy_volume=150.0,
            sell_volume=750.0,
        ),
        Bar(
            datetime(2025, 6, 2, 14, 15, tzinfo=timezone.utc),
            5908.5,
            5910.0,
            5905.0,
            5906.0,
            800.0,
            buy_volume=100.0,
            sell_volume=700.0,
        ),
    ]


def _snapshot(**overrides) -> MarketSnapshot:
    base = dict(
        symbol="ES",
        timeframe="5m",
        current_price=5910.5,
        pdc=5850.0,
        vwap=5880.0,
        pdh=5922.5,
        pdl=5885.0,
        onh=5912.0,
        onl=5888.0,
        vah=5911.0,
        val=5875.0,
        session_high=5912.0,
        session_low=5888.0,
        delta=500,
        buy_volume=5000,
        sell_volume=3000,
        bars=_bars(),
    )
    base.update(overrides)
    return MarketSnapshot(**base)


def _behaviour(**overrides) -> BehaviourResult:
    base = dict(
        behaviour=BehaviourState.BUYER_ABSORPTION,
        acceptance=AcceptanceState.FAILED_AUCTION,
        effort=0.82,
        result=0.18,
        summary="",
        initiative_score=20.0,
        price_direction="UP",
    )
    base.update(overrides)
    return BehaviourResult(**base)


def _auction(**overrides) -> AuctionMapResult:
    base = dict(
        current_price=5910.5,
        levels=[],
        value_position=ValuePosition.ABOVE_VALUE,
        vwap_position=VwapPosition.ABOVE_VWAP,
        nearest_support=None,
        nearest_resistance=None,
        summary="",
    )
    base.update(overrides)
    return AuctionMapResult(**base)


def _structure(**overrides) -> MarketStructureResult:
    base = dict(bias_score=62.0, day_type=DayType.TREND_UP, summary="")
    base.update(overrides)
    return MarketStructureResult(**base)


def _orderflow(**overrides) -> OrderFlowMetrics:
    base = dict(
        buy_volume=5000,
        sell_volume=3000,
        delta=500,
        cumulative_delta=2000,
        trade_count=100,
        avg_trade_size=5.0,
        buyer_control_pct=62.0,
        seller_control_pct=38.0,
        control_state=ControlState.STRONG_BUYERS,
        control_score=70.0,
        summary="",
    )
    base.update(overrides)
    return OrderFlowMetrics(**base)


def _liquidity(**overrides) -> LiquidityResult:
    upside = LiquidityLevel(
        price=5922.5,
        label="PDH",
        side=LiquiditySide.UPSIDE,
        strength=90,
        distance_points=12.0,
        distance_ticks=48,
    )
    base = dict(
        upside=[upside],
        downside=[],
        nearest_upside=upside,
        nearest_downside=None,
        summary="",
    )
    base.update(overrides)
    return LiquidityResult(**base)


def _rr(**overrides) -> tuple[RiskRewardResult, RiskRewardResult]:
    long_rr = RiskRewardResult(
        plan=TradePlan(rr_ratio=2.5),
        direction="long",
        valid=True,
        summary="",
    )
    short_rr = RiskRewardResult(
        plan=TradePlan(rr_ratio=1.5),
        direction="short",
        valid=False,
        summary="",
    )
    if "long_valid" in overrides:
        long_rr = RiskRewardResult(
            plan=TradePlan(rr_ratio=2.5 if overrides["long_valid"] else 1.5),
            direction="long",
            valid=overrides["long_valid"],
            summary="",
        )
    if "short_valid" in overrides:
        short_rr = RiskRewardResult(
            plan=TradePlan(rr_ratio=2.5 if overrides["short_valid"] else 1.5),
            direction="short",
            valid=overrides["short_valid"],
            summary="",
        )
    return long_rr, short_rr


def _analyze(**kwargs):
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = _snapshot(**kwargs.pop("snapshot", {}))
    behaviour = _behaviour(**kwargs.pop("behaviour", {}))
    auction = _auction(**kwargs.pop("auction", {}))
    structure = _structure(**kwargs.pop("structure", {}))
    orderflow = _orderflow(**kwargs.pop("orderflow", {}))
    liquidity = _liquidity(**kwargs.pop("liquidity", {}))
    rr_long, rr_short = _rr(**kwargs.pop("rr", {}))
    return ReversalContinuationEngine().analyze(
        snap, auction, structure, orderflow, behaviour, liquidity, rr_long, rr_short, meta
    )


def _prob_map(result) -> dict[str, int]:
    return {
        "bear_rev": result.bearish_reversal,
        "bull_rev": result.bullish_reversal,
        "bear_cont": result.bearish_continuation,
        "bull_cont": result.bullish_continuation,
    }


def test_engine_probabilities_sum_to_100() -> None:
    result = _analyze()

    total = sum(_prob_map(result).values())
    assert total == 100
    assert 0 <= result.stretch_score <= 100
    assert 0 <= result.confirmation_score <= 100
    assert result.primary_bias
    assert len(result.timeframe_results) == 5
    assert result.consensus_bias
    assert result.explanation


def test_primary_bias_matches_highest_probability() -> None:
    result = _analyze()
    probs = _prob_map(result)
    top_key = max(probs, key=probs.get)  # type: ignore[arg-type]
    top_pct = probs[top_key]
    if top_pct >= 50:
        assert result.primary_key == top_key
        assert result.primary_bias == PRIMARY_LABELS[top_key]
    else:
        assert result.primary_key == "none"
        assert result.primary_bias == "NO STATISTICAL EDGE"
    assert result.confidence_pct == top_pct


def test_engine_bearish_extension_favors_bear_reversal() -> None:
    result = _analyze()

    assert result.bearish_reversal >= result.bullish_reversal
    if result.confidence_pct >= 50:
        assert result.primary_key in ("bear_rev", "bear_cont", "bull_rev", "bull_cont")
    else:
        assert result.primary_key == "none"


def test_bullish_continuation_when_context_aligns() -> None:
    result = _analyze(
        behaviour={"behaviour": BehaviourState.INITIATIVE_BUYING, "acceptance": AcceptanceState.NONE, "effort": 0.7, "result": 0.65},
        structure={"bias_score": 68.0, "day_type": DayType.TREND_UP},
        orderflow={"control_state": ControlState.STRONG_BUYERS, "delta": 800},
        auction={"value_position": ValuePosition.ABOVE_VALUE, "vwap_position": VwapPosition.ABOVE_VWAP},
        rr={"long_valid": True, "short_valid": False},
    )

    assert result.bullish_continuation >= result.bearish_continuation
    assert result.bullish_continuation >= result.bullish_reversal


def test_reversal_requires_setup_signals() -> None:
    neutral = _analyze(
        snapshot={"current_price": 5882.0, "pdc": 5880.0, "vwap": 5881.0},
        behaviour={"behaviour": BehaviourState.NEUTRAL, "acceptance": AcceptanceState.NONE, "effort": 0.4, "result": 0.5},
        auction={"value_position": ValuePosition.INSIDE_VALUE, "vwap_position": VwapPosition.ABOVE_VWAP},
        structure={"bias_score": 50.0, "day_type": DayType.BALANCE},
        orderflow={"control_state": ControlState.NEUTRAL, "delta": 0},
        rr={"long_valid": False, "short_valid": False},
    )
    with_setup = _analyze()

    rev_neutral = neutral.bearish_reversal + neutral.bullish_reversal
    rev_setup = with_setup.bearish_reversal + with_setup.bullish_reversal
    assert rev_setup > rev_neutral


def test_top_reasons_limited_to_three() -> None:
    result = _analyze()
    assert len(result.reasons) <= 3
    assert all(isinstance(r, str) and r for r in result.reasons)


def test_reversal_panel_renders_sections() -> None:
    result = _analyze()
    html = render_reversal_panel(result)

    assert "rcp-panel" in html
    assert "PRIMARY BIAS" in html
    assert "TOP REASONS" in html
    assert "DISTANCE FROM LEVELS" in html
    assert "STRETCH SCORE" in html
    assert "CONFIRMATION SCORE" in html
    assert "SIGNALS" in html
    assert "PROBABILITY BY TIMEFRAME" in html
    assert "CONSENSUS (1m - 1H)" in html
    assert "EXPLANATION" in html
    assert "OFD PROB ENGINE v2.0" in html
    assert "TIMEFRAME: 5M" in html
    assert "BEARISH REVERSAL" in html or "BULLISH" in html
