"""Timeframe labels for header selector and internal bar engines."""

from __future__ import annotations

# Header display values → internal engine keys
TIMEFRAME_ALIASES: dict[str, str] = {
    "D": "Daily",
    "W": "Weekly",
    "M": "Monthly",
}

TIMEFRAME_DISPLAY: dict[str, str] = {
    "Daily": "D",
    "Weekly": "W",
    "Monthly": "M",
}


def normalize_timeframe(timeframe: str) -> str:
    key = timeframe.strip()
    return TIMEFRAME_ALIASES.get(key, key)


def display_timeframe(timeframe: str) -> str:
    canonical = normalize_timeframe(timeframe)
    return TIMEFRAME_DISPLAY.get(canonical, canonical)
