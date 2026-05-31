from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class LiquiditySide(str, Enum):
    UPSIDE = "upside"
    DOWNSIDE = "downside"


@dataclass(frozen=True)
class LiquidityLevel:
    price: float
    label: str
    side: LiquiditySide
    strength: float  # 0-100
    distance_points: float
    distance_ticks: int

    @property
    def is_above(self) -> bool:
        return self.side == LiquiditySide.UPSIDE
