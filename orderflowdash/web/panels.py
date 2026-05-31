"""Panel registry for dashboard skeleton (Phase 0)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PanelSpec:
    panel_id: str
    title: str


ROW_INTEL: tuple[PanelSpec, ...] = (
    PanelSpec("intel-mkt", "MARKET INTERNALS"),
    PanelSpec("intel-vol", "VOLATILITY STATE"),
    PanelSpec("intel-inv", "INVENTORY (FUTURES)"),
    PanelSpec("intel-day", "DAY TYPE"),
    PanelSpec("intel-news", "ALERTES"),
)

ROW_MAIN: tuple[PanelSpec, ...] = (
    PanelSpec("chart", "CHART"),
    PanelSpec("auction", "AUCTION MAP"),
    PanelSpec("htf", "HTF BIAS"),
    PanelSpec("acceptance", "ACCEPTANCE / REJECTION"),
)

ROW_ANALYTICS: tuple[PanelSpec, ...] = (
    PanelSpec("orderflow", "ORDER FLOW CONTROL"),
    PanelSpec("behaviour", "BEHAVIOUR / EFFORT VS RESULT"),
    PanelSpec("liquidity", "LIQUIDITY POOL (NEAREST)"),
    PanelSpec("rr", "RISK / REWARD CALCULATOR"),
)

ROW_DECISION: tuple[PanelSpec, ...] = (
    PanelSpec("trade-quality", "TRADE QUALITY SCORE"),
    PanelSpec("scores", "SCORES"),
    PanelSpec("decision", "FINAL DECISION"),
    PanelSpec("alerts", "REVERSAL & CONTINUATION PROBABILITY"),
)

ALL_PANELS: tuple[PanelSpec, ...] = ROW_INTEL + ROW_MAIN + ROW_ANALYTICS + ROW_DECISION

TIMEFRAMES: tuple[str, ...] = ("1m", "2m", "5m", "15m", "1H", "4H", "Daily", "Weekly", "Monthly")
SESSIONS: tuple[str, ...] = ("NY OPEN", "LONDON", "ASIA", "RTH")
