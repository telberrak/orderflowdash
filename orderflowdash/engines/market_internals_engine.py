"""Market internals engine — SPY, VIX, TICK, ADD, internals bias."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from orderflowdash.data.market_state import MarketSnapshot
from orderflowdash.engines.pipeline import AnalysisBundle
from orderflowdash.models.data_mode import DataMode
from orderflowdash.models.instrument_metadata import InstrumentMetadata
from orderflowdash.models.market_internals_feed import InternalsSource, MarketInternalsFeed


class InternalsBias(str, Enum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


@dataclass
class MetricReading:
    value: float | int | None
    source: InternalsSource


@dataclass
class MarketInternalsResult:
    equity_label: str
    equity: MetricReading
    vix: MetricReading
    tick_metric: MetricReading
    add_metric: MetricReading
    internals_bias: InternalsBias
    simulated: bool = False
    replayed: bool = False
    confirmation_count: int = 0


class MarketInternalsEngine:
    """Market breadth internals with LIVE / SIMULATION data rules."""

    _NQ_SYMBOLS = frozenset({"NQ", "MNQ"})
    _SIM_SOURCES = frozenset({"mock", "simulation"})

    def analyze(
        self,
        snapshot: MarketSnapshot,
        bundle: AnalysisBundle,
        meta: InstrumentMetadata,
        *,
        data_mode: DataMode = DataMode.SIMULATION,
    ) -> MarketInternalsResult:
        del meta
        nq = self._is_nq(snapshot.symbol)
        equity_label = "QQQ" if nq else "SPY"
        feed, simulated, replayed = self._resolve_feed(snapshot, bundle, data_mode)

        equity_value = feed.qqq_pct if nq else feed.spy_pct
        equity = self._metric(equity_value, feed.source, simulated, replayed)
        vix = self._metric(feed.vix_pct, feed.source, simulated, replayed)
        tick_metric = self._metric(feed.tick, feed.source, simulated, replayed)
        add_metric = self._metric(feed.add, feed.source, simulated, replayed)

        votes = self._confirmation_votes(feed, nq=nq)
        bias = self._internals_bias(votes)

        return MarketInternalsResult(
            equity_label=equity_label,
            equity=equity,
            vix=vix,
            tick_metric=tick_metric,
            add_metric=add_metric,
            internals_bias=bias,
            simulated=simulated,
            replayed=replayed,
            confirmation_count=len(votes),
        )

    def _is_nq(self, symbol: str) -> bool:
        return symbol.upper() in self._NQ_SYMBOLS

    def _metric(
        self,
        value: float | int | None,
        feed_source: str,
        simulated: bool,
        replayed: bool,
    ) -> MetricReading:
        if value is None:
            return MetricReading(None, InternalsSource.UNAVAILABLE)
        if simulated or feed_source == "simulated":
            return MetricReading(value, InternalsSource.SIMULATED)
        if replayed or feed_source == "replayed":
            return MetricReading(value, InternalsSource.REPLAYED)
        if feed_source == "live":
            return MetricReading(value, InternalsSource.LIVE)
        return MetricReading(None, InternalsSource.UNAVAILABLE)

    def _resolve_feed(
        self,
        snapshot: MarketSnapshot,
        bundle: AnalysisBundle,
        data_mode: DataMode,
    ) -> tuple[MarketInternalsFeed, bool, bool]:
        attached = snapshot.internals_feed
        if isinstance(attached, MarketInternalsFeed):
            source = (attached.source or "unavailable").lower()
            if data_mode == DataMode.LIVE:
                if source == "live":
                    return attached, False, False
                return MarketInternalsFeed(), False, False
            if source == "replayed":
                return attached, False, True
            if source == "live":
                return attached, False, False

        if data_mode == DataMode.LIVE:
            return MarketInternalsFeed(), False, False

        if isinstance(attached, MarketInternalsFeed) and (attached.source or "").lower() == "replayed":
            return attached, False, True

        if self._should_simulate(snapshot, data_mode):
            return self._simulated_feed(snapshot, bundle), True, False

        return MarketInternalsFeed(), False, False

    def _should_simulate(self, snapshot: MarketSnapshot, data_mode: DataMode) -> bool:
        if data_mode != DataMode.SIMULATION:
            return False
        return self._has_simulated_feed(snapshot)

    def _has_simulated_feed(self, snapshot: MarketSnapshot) -> bool:
        source = (snapshot.data_source or "").lower()
        if source.split()[0] in self._SIM_SOURCES:
            return True
        return source.startswith("simulation") or source.startswith("mock")

    def _simulated_feed(
        self,
        snapshot: MarketSnapshot,
        bundle: AnalysisBundle,
    ) -> MarketInternalsFeed:
        spy, vix, tick, add = self._simulated_metrics(snapshot, bundle)
        score = bundle.structure.bias_score if bundle.structure.bias_score is not None else 50.0
        seed = int(abs(snapshot.current_price * 100) + score) % 97
        blend = self._blend(snapshot, bundle)

        def leader(mult: float, offset: int) -> float:
            return round(blend * mult + (seed + offset) % 17 / 800.0, 2)

        return MarketInternalsFeed(
            spy_pct=spy,
            qqq_pct=round(blend * 0.58 + (seed % 11) / 900.0, 2),
            vix_pct=vix,
            tick=tick,
            add=add,
            sector_breadth_pct=round(blend * 0.45 + (seed % 13) / 700.0, 2),
            nvda_pct=leader(0.72, 1),
            msft_pct=leader(0.55, 2),
            aapl_pct=leader(0.48, 3),
            amzn_pct=leader(0.52, 4),
            meta_pct=leader(0.50, 5),
            googl_pct=leader(0.46, 6),
            source="simulated",
        )

    def _blend(self, snapshot: MarketSnapshot, bundle: AnalysisBundle) -> float:
        score = bundle.structure.bias_score if bundle.structure.bias_score is not None else 50.0
        norm = max(-1.0, min(1.0, (score - 50.0) / 50.0))
        buyer_pct = bundle.orderflow.buyer_control_pct
        flow_norm = max(-1.0, min(1.0, (buyer_pct - 50.0) / 50.0))
        return norm * 0.65 + flow_norm * 0.35

    def _simulated_metrics(
        self,
        snapshot: MarketSnapshot,
        bundle: AnalysisBundle,
    ) -> tuple[float, float, int, int]:
        blend = self._blend(snapshot, bundle)
        score = bundle.structure.bias_score if bundle.structure.bias_score is not None else 50.0
        seed = int(abs(snapshot.current_price * 100) + score) % 97
        jitter = (seed - 48) / 2400.0

        spy = round(blend * 0.55 + jitter, 2)
        vix = round(-blend * 2.8 - jitter * 2, 2)
        tick = int(round(blend * 900 + (bundle.orderflow.buyer_control_pct - 50) / 50 * 250 + (seed % 120)))
        add = int(round(blend * 2100 + (bundle.orderflow.buyer_control_pct - 50) / 50 * 600 + (seed % 300)))
        return spy, vix, tick, add

    def _confirmation_votes(self, feed: MarketInternalsFeed, *, nq: bool) -> list[int]:
        votes: list[int] = []
        if nq:
            for value in (
                feed.qqq_pct,
                feed.vix_pct,
                feed.nvda_pct,
                feed.msft_pct,
                feed.aapl_pct,
                feed.amzn_pct,
                feed.meta_pct,
                feed.googl_pct,
            ):
                vote = self._vote_value(value, inverse=value is feed.vix_pct)
                if vote is not None:
                    votes.append(vote)
        else:
            for value in (feed.spy_pct, feed.vix_pct, feed.tick, feed.add, feed.sector_breadth_pct):
                inverse = value is feed.vix_pct
                vote = self._vote_value(value, inverse=inverse)
                if vote is not None:
                    votes.append(vote)
        return votes

    def _vote_value(self, value: float | int | None, *, inverse: bool) -> int | None:
        if value is None:
            return None
        if isinstance(value, float):
            if value > 0:
                vote = 1
            elif value < 0:
                vote = -1
            else:
                vote = 0
        else:
            if value > 0:
                vote = 1
            elif value < 0:
                vote = -1
            else:
                vote = 0
        return -vote if inverse else vote

    def _internals_bias(self, votes: list[int]) -> InternalsBias:
        if not votes:
            return InternalsBias.NEUTRAL
        bullish = sum(1 for vote in votes if vote > 0)
        bearish = sum(1 for vote in votes if vote < 0)
        if bullish > bearish:
            return InternalsBias.BULLISH
        if bearish > bullish:
            return InternalsBias.BEARISH
        return InternalsBias.NEUTRAL
