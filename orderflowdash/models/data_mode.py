"""Data source mode for OrderFlowDash."""

from enum import Enum


class DataMode(str, Enum):
    LIVE = "live"
    SIMULATION = "simulation"
