from __future__ import annotations

from dataclasses import dataclass

from orderflowdash.data.market_state import MarketSnapshot
from orderflowdash.engines.absorption_exhaustion_engine import AbsorptionExhaustionEngine
from orderflowdash.engines.auction_levels_engine import AuctionLevelsEngine
from orderflowdash.engines.conflict_engine import ConflictResult
from orderflowdash.engines.decision_engine import DecisionEngine
from orderflowdash.engines.liquidity_engine import LiquidityEngine
from orderflowdash.engines.market_structure_engine import MarketStructureEngine
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetricsEngine
from orderflowdash.engines.reversal_continuation_engine import ReversalContinuationEngine
from orderflowdash.engines.risk_reward_engine import RiskRewardEngine
from orderflowdash.models.instrument_metadata import InstrumentMetadata
from orderflowdash.models.trade_decision import TradeDecision
from orderflowdash.engines.volume_profile_engine import VolumeProfileEngine, VolumeProfileResult


@dataclass
class AnalysisBundle:
    auction: object
    structure: object
    orderflow: object
    behaviour: object
    liquidity: object
    rr_long: object
    rr_short: object
    decision: TradeDecision
    conflict: ConflictResult | None = None
    volume_profile: VolumeProfileResult | None = None
    reversal: object | None = None


class AnalysisPipeline:
    """Orchestrates all engines for a single market snapshot."""

    def __init__(self) -> None:
        self.auction_engine = AuctionLevelsEngine()
        self.structure_engine = MarketStructureEngine()
        self.orderflow_engine = OrderFlowMetricsEngine()
        self.behaviour_engine = AbsorptionExhaustionEngine()
        self.liquidity_engine = LiquidityEngine()
        self.rr_engine = RiskRewardEngine()
        self.decision_engine = DecisionEngine()
        self.volume_engine = VolumeProfileEngine()
        self.reversal_engine = ReversalContinuationEngine()

    def run(self, snapshot: MarketSnapshot, meta: InstrumentMetadata) -> AnalysisBundle:
        volume_profile = self.volume_engine.from_bars(snapshot.bars, meta.tick_size)
        if volume_profile is None and snapshot.recent_ticks:
            volume_profile = self.volume_engine.from_ticks(snapshot.recent_ticks, meta.tick_size)

        auction = self.auction_engine.analyze(snapshot, meta)
        structure = self.structure_engine.analyze(snapshot)
        orderflow = self.orderflow_engine.analyze(snapshot)
        behaviour = self.behaviour_engine.analyze(snapshot, meta, orderflow=orderflow)
        liquidity = self.liquidity_engine.analyze(snapshot, meta)

        rr_long = self.rr_engine.analyze(snapshot, meta, liquidity, "long", behaviour)
        rr_short = self.rr_engine.analyze(snapshot, meta, liquidity, "short", behaviour)

        reversal = self.reversal_engine.analyze(
            snapshot,
            auction,
            structure,
            orderflow,
            behaviour,
            liquidity,
            rr_long,
            rr_short,
            meta,
        )
        conflict = self.decision_engine.conflict_engine.analyze(
            auction, structure, orderflow, behaviour
        )
        decision = self.decision_engine.analyze(
            auction,
            structure,
            orderflow,
            behaviour,
            liquidity,
            rr_long,
            rr_short,
            reversal,
        )

        return AnalysisBundle(
            auction=auction,
            structure=structure,
            orderflow=orderflow,
            behaviour=behaviour,
            liquidity=liquidity,
            rr_long=rr_long,
            rr_short=rr_short,
            decision=decision,
            conflict=conflict,
            volume_profile=volume_profile,
            reversal=reversal,
        )
