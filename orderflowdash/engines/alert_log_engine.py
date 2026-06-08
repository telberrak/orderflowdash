"""Alert log engine — event-driven trading alert feed for ALERTES panel."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from orderflowdash.data.market_state import BehaviourState, MarketSnapshot
from orderflowdash.engines.absorption_exhaustion_engine import (
    BUYER_ABSORPTION_STATES,
    SELLER_ABSORPTION_STATES,
)
from orderflowdash.engines.acceptance_engine import AcceptanceEngine
from orderflowdash.engines.decision_engine import DecisionEngine
from orderflowdash.engines.pipeline import AnalysisBundle
from orderflowdash.models.data_mode import DataMode
from orderflowdash.models.instrument_metadata import InstrumentMetadata

_ET = ZoneInfo("America/New_York")
_MAX_VISIBLE = 10
_MAX_HISTORY = 100
_COOLDOWN_SEC = 60


@dataclass
class AlertLogEntry:
    timestamp: datetime
    severity: str  # INFO | WARN | CRITICAL
    category: str
    message: str
    simulation: bool = False

    @property
    def level(self) -> str:
        return self.severity

    def time_label(self) -> str:
        ts = self.timestamp
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        local = ts.astimezone(_ET)
        if self.simulation:
            return local.strftime("%Y-%m-%d %H:%M:%S ET")
        return local.strftime("%H:%M:%S ET")


@dataclass
class _Candidate:
    key: str
    severity: str
    category: str
    message: str
    active: bool = True


@dataclass
class _SymbolState:
    history: list[AlertLogEntry] = field(default_factory=list)
    prev_active: dict[str, bool] = field(default_factory=dict)
    last_emit: dict[str, float] = field(default_factory=dict)
    prev_behaviour: str | None = None
    prev_vwap_side: str | None = None
    swept_above: set[str] = field(default_factory=set)
    swept_below: set[str] = field(default_factory=set)
    long_setup_active: bool = False
    short_setup_active: bool = False
    feed_failure_active: bool = False


class AlertLogEngine:
    """Stateful, event-driven alert feed with duplicate suppression."""

    def __init__(self) -> None:
        self._state: dict[str, _SymbolState] = {}
        self._acceptance_engine = AcceptanceEngine()
        self._decision_engine = DecisionEngine()

    def analyze(
        self,
        snapshot: MarketSnapshot,
        bundle: AnalysisBundle,
        meta: InstrumentMetadata,
        *,
        data_mode: DataMode = DataMode.SIMULATION,
    ) -> list[AlertLogEntry]:
        symbol = snapshot.symbol.upper()
        state = self._state.setdefault(symbol, _SymbolState())
        event_ts = self._event_timestamp(snapshot)
        simulation = data_mode == DataMode.SIMULATION

        candidates = self._evaluate_candidates(snapshot, bundle, meta, state, data_mode)
        active_keys = {c.key for c in candidates if c.active}

        for candidate in candidates:
            was_active = state.prev_active.get(candidate.key, False)
            state.prev_active[candidate.key] = candidate.active

            if not candidate.active:
                continue

            rising_edge = not was_active
            if not rising_edge:
                continue

            last = state.last_emit.get(candidate.key)
            if last is not None and (event_ts.timestamp() - last) < _COOLDOWN_SEC:
                continue

            state.last_emit[candidate.key] = event_ts.timestamp()
            state.history.append(
                AlertLogEntry(
                    timestamp=event_ts,
                    severity=candidate.severity,
                    category=candidate.category,
                    message=candidate.message,
                    simulation=simulation,
                )
            )

        for key in list(state.prev_active):
            if key not in active_keys:
                state.prev_active[key] = False

        if len(state.history) > _MAX_HISTORY:
            state.history = state.history[-_MAX_HISTORY:]

        visible = list(reversed(state.history[-_MAX_VISIBLE:]))
        return visible

    def _event_timestamp(self, snapshot: MarketSnapshot) -> datetime:
        ts = snapshot.timestamp
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return ts

    def _evaluate_candidates(
        self,
        snapshot: MarketSnapshot,
        bundle: AnalysisBundle,
        meta: InstrumentMetadata,
        state: _SymbolState,
        data_mode: DataMode,
    ) -> list[_Candidate]:
        candidates: list[_Candidate] = []
        behaviour = bundle.behaviour
        orderflow = bundle.orderflow
        liquidity = bundle.liquidity
        decision = bundle.decision
        rr_long = bundle.rr_long
        rr_short = bundle.rr_short

        if data_mode == DataMode.LIVE and not snapshot.connected:
            candidates.append(
                _Candidate(
                    key="system:feed_failure",
                    severity="CRITICAL",
                    category="SYSTEM",
                    message="Data feed failure",
                )
            )
            state.feed_failure_active = True
        else:
            state.feed_failure_active = False

        self._orderflow_candidates(snapshot, behaviour, orderflow, state, candidates)
        self._liquidity_candidates(snapshot, meta, liquidity, state, candidates)
        self._auction_candidates(snapshot, meta, candidates)
        self._risk_candidates(rr_long, rr_short, candidates)
        self._setup_candidates(bundle, decision, rr_long, rr_short, state, candidates)
        self._vwap_candidates(snapshot, meta, state, candidates)

        return candidates

    def _orderflow_candidates(
        self,
        snapshot: MarketSnapshot,
        behaviour,
        orderflow,
        state: _SymbolState,
        out: list[_Candidate],
    ) -> None:
        delta = snapshot.delta
        effort = behaviour.effort
        result_score = behaviour.result_score
        current = behaviour.behaviour.value

        if (
            behaviour.behaviour in BUYER_ABSORPTION_STATES
            and delta < 0
            and effort > 0.50
            and result_score <= 15
        ):
            out.append(
                _Candidate(
                    key="of:buyer_absorption",
                    severity="WARN",
                    category="ORDER FLOW",
                    message="Aggressive sellers active but price is not moving lower. Buyer absorption detected.",
                )
            )

        if (
            behaviour.behaviour in SELLER_ABSORPTION_STATES
            and delta > 0
            and effort > 0.50
            and result_score <= 15
        ):
            out.append(
                _Candidate(
                    key="of:seller_absorption",
                    severity="WARN",
                    category="ORDER FLOW",
                    message="Aggressive buyers active but price is not moving higher. Seller absorption detected.",
                )
            )

        if behaviour.behaviour == BehaviourState.BUYER_EXHAUSTION:
            out.append(
                _Candidate(
                    key="of:buyer_exhaustion",
                    severity="WARN",
                    category="ORDER FLOW",
                    message="Buyer exhaustion detected",
                )
            )
        if behaviour.behaviour == BehaviourState.SELLER_EXHAUSTION:
            out.append(
                _Candidate(
                    key="of:seller_exhaustion",
                    severity="WARN",
                    category="ORDER FLOW",
                    message="Seller exhaustion detected",
                )
            )

        if behaviour.behaviour == BehaviourState.INITIATIVE_BUYING and state.prev_behaviour != current:
            out.append(
                _Candidate(
                    key="of:initiative_buying",
                    severity="INFO",
                    category="ORDER FLOW",
                    message="Initiative buying detected.",
                )
            )
        if behaviour.behaviour == BehaviourState.INITIATIVE_SELLING and state.prev_behaviour != current:
            out.append(
                _Candidate(
                    key="of:initiative_selling",
                    severity="INFO",
                    category="ORDER FLOW",
                    message="Initiative selling detected.",
                )
            )

        state.prev_behaviour = current

    def _liquidity_candidates(
        self,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        liquidity,
        state: _SymbolState,
        out: list[_Candidate],
    ) -> None:
        price = snapshot.current_price
        near_ticks = 20

        levels = [
            ("ONH", snapshot.onh),
            ("ONL", snapshot.onl),
            ("PDH", snapshot.pdh),
            ("PDL", snapshot.pdl),
            ("VAH", snapshot.vah),
            ("VAL", snapshot.val),
        ]

        prev_price = price
        if snapshot.recent_ticks and len(snapshot.recent_ticks) >= 2:
            prev_price = snapshot.recent_ticks[-2].price
        elif snapshot.bars and len(snapshot.bars) >= 2:
            prev_price = snapshot.bars[-2].close

        for label, level in levels:
            if level is None:
                continue
            dist_ticks = meta.ticks_from_points(abs(price - level))
            if dist_ticks <= near_ticks:
                out.append(
                    _Candidate(
                        key=f"liq:approach:{label}",
                        severity="INFO",
                        category="LIQUIDITY",
                        message=f"Price approaching {label} {level:.2f}",
                    )
                )

            if prev_price < level <= price and label not in state.swept_above:
                state.swept_above.add(label)
                out.append(
                    _Candidate(
                        key=f"liq:sweep_above:{label}",
                        severity="INFO",
                        category="LIQUIDITY",
                        message=f"Liquidity sweep above {label}.",
                    )
                )
            if prev_price > level >= price and label not in state.swept_below:
                state.swept_below.add(label)
                out.append(
                    _Candidate(
                        key=f"liq:sweep_below:{label}",
                        severity="INFO",
                        category="LIQUIDITY",
                        message=f"Liquidity sweep below {label}.",
                    )
                )

        if liquidity.nearest_upside and liquidity.nearest_upside.distance_ticks <= near_ticks:
            n = liquidity.nearest_upside
            out.append(
                _Candidate(
                    key=f"liq:near:{n.label}:up",
                    severity="INFO",
                    category="LIQUIDITY",
                    message=f"Price approaching {n.label} {n.price:.2f}",
                )
            )
        if liquidity.nearest_downside and liquidity.nearest_downside.distance_ticks <= near_ticks:
            n = liquidity.nearest_downside
            out.append(
                _Candidate(
                    key=f"liq:near:{n.label}:down",
                    severity="INFO",
                    category="LIQUIDITY",
                    message=f"Price approaching {n.label} {n.price:.2f}",
                )
            )

    def _auction_candidates(
        self,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        out: list[_Candidate],
    ) -> None:
        acceptance = self._acceptance_engine.analyze(snapshot, meta)

        if acceptance.failed_auction == "YES":
            level = acceptance.rejection_level if acceptance.rejection_level != "NONE" else "key level"
            out.append(
                _Candidate(
                    key=f"auction:failed:{level}",
                    severity="CRITICAL",
                    category="AUCTION",
                    message=f"Failed auction above {level}.",
                )
            )

        if acceptance.rejection_level and acceptance.rejection_level not in ("NONE", ""):
            out.append(
                _Candidate(
                    key=f"auction:reject:{acceptance.rejection_level}",
                    severity="WARN",
                    category="AUCTION",
                    message=f"Rejection above {acceptance.rejection_level}.",
                )
            )

        major = {"VAH", "ONH", "PDH", "VAL", "ONL", "PDL"}
        for row in acceptance.levels:
            if row.status == "ACCEPTED" and row.label in major:
                out.append(
                    _Candidate(
                        key=f"auction:accepted:{row.label}",
                        severity="CRITICAL",
                        category="AUCTION",
                        message=f"Accepted breakout above {row.label}.",
                    )
                )
            elif row.status == "TESTING" and row.label in major:
                side = "resistance" if row.label in ("VAH", "ONH", "PDH") else "support"
                out.append(
                    _Candidate(
                        key=f"auction:testing:{row.label}",
                        severity="WARN",
                        category="AUCTION",
                        message=f"Testing major {side} at {row.label}.",
                    )
                )

    def _risk_candidates(
        self,
        rr_long,
        rr_short,
        out: list[_Candidate],
    ) -> None:
        if rr_long.plan.rr_ratio is not None and rr_long.plan.rr_ratio < 2.0:
            out.append(
                _Candidate(
                    key="risk:poor_rr_long",
                    severity="WARN",
                    category="RISK",
                    message="Long setup RR below threshold.",
                )
            )
        if rr_short.plan.rr_ratio is not None and rr_short.plan.rr_ratio < 2.0:
            out.append(
                _Candidate(
                    key="risk:poor_rr_short",
                    severity="WARN",
                    category="RISK",
                    message="Short setup RR below threshold.",
                )
            )

        if rr_long.plan.rr_ratio is not None and rr_long.plan.rr_ratio >= 3.0:
            out.append(
                _Candidate(
                    key="risk:excellent_rr_long",
                    severity="INFO",
                    category="RISK",
                    message="High-quality RR opportunity detected.",
                )
            )
        if rr_short.plan.rr_ratio is not None and rr_short.plan.rr_ratio >= 3.0:
            out.append(
                _Candidate(
                    key="risk:excellent_rr_short",
                    severity="INFO",
                    category="RISK",
                    message="High-quality RR opportunity detected.",
                )
            )

    def _setup_candidates(
        self,
        bundle: AnalysisBundle,
        decision,
        rr_long,
        rr_short,
        state: _SymbolState,
        out: list[_Candidate],
    ) -> None:
        long_blockers = self._decision_engine._major_long_blockers(
            bundle.behaviour, bundle.orderflow, bundle.liquidity
        )
        short_blockers = self._decision_engine._major_short_blockers(
            bundle.behaviour, bundle.orderflow, bundle.liquidity
        )

        long_valid = decision.long_score >= 75 and rr_long.valid and not long_blockers
        short_valid = decision.short_score >= 75 and rr_short.valid and not short_blockers

        if long_valid and not state.long_setup_active:
            out.append(
                _Candidate(
                    key="setup:long",
                    severity="CRITICAL",
                    category="RISK",
                    message="High-quality LONG setup available.",
                )
            )
        if short_valid and not state.short_setup_active:
            out.append(
                _Candidate(
                    key="setup:short",
                    severity="CRITICAL",
                    category="RISK",
                    message="High-quality SHORT setup available.",
                )
            )

        state.long_setup_active = long_valid
        state.short_setup_active = short_valid

    def _vwap_candidates(
        self,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        state: _SymbolState,
        out: list[_Candidate],
    ) -> None:
        vwap = snapshot.vwap
        if vwap is None:
            return

        price = snapshot.current_price
        band = meta.points_from_ticks(4)
        side = "above" if price > vwap + band else "below" if price < vwap - band else "at"

        if state.prev_vwap_side == "below" and side == "above":
            out.append(
                _Candidate(
                    key="auction:vwap_reclaimed",
                    severity="INFO",
                    category="AUCTION",
                    message="VWAP reclaimed",
                )
            )
        elif state.prev_vwap_side == "above" and side == "below":
            out.append(
                _Candidate(
                    key="auction:vwap_lost",
                    severity="INFO",
                    category="AUCTION",
                    message="VWAP lost",
                )
            )

        if side != "at":
            state.prev_vwap_side = side

    def reset(self, symbol: str | None = None) -> None:
        if symbol is None:
            self._state.clear()
        else:
            self._state.pop(symbol.upper(), None)
