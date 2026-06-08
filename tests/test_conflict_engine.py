"""Conflict engine tests."""

from __future__ import annotations

from orderflowdash.data.market_state import Bias, ControlState, VwapPosition
from orderflowdash.engines.absorption_exhaustion_engine import BehaviourResult
from orderflowdash.engines.auction_levels_engine import AuctionMapResult
from orderflowdash.engines.conflict_engine import ConflictEngine
from orderflowdash.engines.market_structure_engine import MarketStructureResult, TimeframeBias
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.data.market_state import BehaviourState, AcceptanceState


def test_high_conflict_mixed_htf_and_flow() -> None:
    engine = ConflictEngine()
    structure = MarketStructureResult(
        bias_score=60.0,
        timeframe_biases=[
            TimeframeBias("Daily", Bias.BULLISH, 50, True),
            TimeframeBias("4H", Bias.BEARISH, -50, True),
            TimeframeBias("1H", Bias.BEARISH, -50, True),
        ],
    )
    auction = AuctionMapResult(
        current_price=5900.0,
        levels=[],
        value_position=None,
        vwap_position=VwapPosition.ABOVE_VWAP,
        nearest_support=None,
        nearest_resistance=None,
        summary="",
    )
    orderflow = OrderFlowMetrics(
        buy_volume=400,
        sell_volume=900,
        delta=-500,
        cumulative_delta=-500,
        trade_count=50,
        avg_trade_size=5.0,
        buyer_control_pct=30.0,
        seller_control_pct=70.0,
        control_state=ControlState.STRONG_SELLERS,
        control_score=30.0,
        summary="",
    )
    behaviour = BehaviourResult(
        behaviour=BehaviourState.SELLER_ABSORPTION,
        acceptance=AcceptanceState.NONE,
        effort=0.7,
        result=0.5,
        summary="",
        initiative_score=-20.0,
        price_direction="FLAT",
    )
    result = engine.analyze(auction, structure, orderflow, behaviour)
    assert result.level in ("MEDIUM", "HIGH")
    assert len(result.reasons) >= 1
