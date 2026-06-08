"""Panel registry and header control constants."""

from __future__ import annotations

from dataclasses import dataclass

from orderflowdash.web.timeframes import display_timeframe, normalize_timeframe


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

# Internal timeframe keys (normalized for engines)
TIMEFRAMES: tuple[str, ...] = (
    "1m",
    "2m",
    "5m",
    "15m",
    "1H",
    "4H",
    "Daily",
    "Weekly",
    "Monthly",
)

# Header selector display order
TIMEFRAME_OPTIONS: tuple[str, ...] = tuple(display_timeframe(tf) for tf in TIMEFRAMES)

SESSIONS: tuple[str, ...] = (
    "Asia",
    "London",
    "Pre-Market",
    "NY Open",
    "NY Midday",
    "NY Afternoon",
    "Power Hour",
    "Full Session",
    "Custom",
)

HEADER_INSTRUMENTS: tuple[str, ...] = (
    "ES",
    "MES",
    "NQ",
    "MNQ",
    "CL",
    "MCL",
    "GC",
    "MGC",
    "RTY",
    "YM",
    "ZN",
    "6E",
)

SIM_SPEEDS: tuple[int, ...] = (1, 2, 5, 10, 25, 50, 100)


def header_instruments(registry_symbols: list[str]) -> list[str]:
    allowed = {s.upper() for s in registry_symbols}
    return [sym for sym in HEADER_INSTRUMENTS if sym in allowed]


def is_valid_timeframe(timeframe: str) -> bool:
    return normalize_timeframe(timeframe) in TIMEFRAMES
