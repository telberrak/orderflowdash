"""Score → edge band and readiness labels."""

from __future__ import annotations

EDGE_NO = "NO EDGE"
EDGE_WEAK = "WEAK"
EDGE_DEV = "DEVELOPING"
EDGE_TRADE = "TRADEABLE"
EDGE_STRONG = "STRONG"

ACTIVE_SCORE = 85
SETUP_SCORE = 65
OPPOSITE_MAX = 35
TRADEABLE_SCORE = 75


def edge_band(score: float) -> str:
    if score >= 90:
        return EDGE_STRONG
    if score >= TRADEABLE_SCORE:
        return EDGE_TRADE
    if score >= 60:
        return EDGE_DEV
    if score >= 40:
        return EDGE_WEAK
    return EDGE_NO


def readiness_label(score: float) -> str:
    if score >= 86:
        return "High Conviction"
    if score >= 71:
        return "Tradeable"
    if score >= 51:
        return "Developing"
    if score >= 31:
        return "Weak"
    return "Not Tradeable"


def is_tradeable_band(score: float) -> bool:
    return score >= TRADEABLE_SCORE
