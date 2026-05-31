from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class VolumeProfileResult:
    poc: float
    vah: float
    val: float
    hvn_levels: list[float] = field(default_factory=list)
    lvn_levels: list[float] = field(default_factory=list)
    total_volume: float = 0.0


class VolumeProfileEngine:
    """Compute POC, VAH, VAL, HVN, and LVN from bars or ticks."""

    def __init__(self, value_area_pct: float = 0.70) -> None:
        self.value_area_pct = value_area_pct

    def from_bars(
        self,
        bars: list,
        tick_size: float,
        value_area_pct: float | None = None,
    ) -> VolumeProfileResult | None:
        if not bars or tick_size <= 0:
            return None

        profile: dict[float, float] = {}
        for bar in bars:
            self._distribute_bar_volume(profile, bar, tick_size)

        return self._build_profile(profile, tick_size, value_area_pct)

    def from_ticks(
        self,
        ticks: list,
        tick_size: float,
        value_area_pct: float | None = None,
    ) -> VolumeProfileResult | None:
        if not ticks or tick_size <= 0:
            return None

        profile: dict[float, float] = {}
        for tick in ticks:
            price = self._round_to_tick(tick.price, tick_size)
            profile[price] = profile.get(price, 0.0) + tick.size

        return self._build_profile(profile, tick_size, value_area_pct)

    def _distribute_bar_volume(
        self, profile: dict[float, float], bar, tick_size: float
    ) -> None:
        low = self._round_to_tick(bar.low, tick_size)
        high = self._round_to_tick(bar.high, tick_size)
        if high < low:
            low, high = high, low

        steps = max(1, int(round((high - low) / tick_size)) + 1)
        vol_per = bar.volume / steps
        price = low
        while price <= high + tick_size * 0.01:
            p = self._round_to_tick(price, tick_size)
            profile[p] = profile.get(p, 0.0) + vol_per
            price += tick_size

    def _build_profile(
        self,
        profile: dict[float, float],
        tick_size: float,
        value_area_pct: float | None,
    ) -> VolumeProfileResult | None:
        if not profile:
            return None

        va_pct = value_area_pct if value_area_pct is not None else self.value_area_pct
        sorted_prices = sorted(profile.keys())
        total = sum(profile.values())
        if total <= 0:
            return None

        poc = max(profile, key=profile.get)
        vah, val = self._value_area(profile, poc, sorted_prices, total, va_pct)
        hvn = self._find_hvn(profile, sorted_prices, poc)
        lvn = self._find_lvn(profile, sorted_prices, poc)

        return VolumeProfileResult(
            poc=poc,
            vah=vah,
            val=val,
            hvn_levels=hvn,
            lvn_levels=lvn,
            total_volume=total,
        )

    def _value_area(
        self,
        profile: dict[float, float],
        poc: float,
        sorted_prices: list[float],
        total: float,
        va_pct: float,
    ) -> tuple[float, float]:
        target = total * va_pct
        poc_idx = sorted_prices.index(poc)
        accumulated = profile[poc]
        low_idx = poc_idx
        high_idx = poc_idx

        while accumulated < target and (low_idx > 0 or high_idx < len(sorted_prices) - 1):
            vol_below = profile[sorted_prices[low_idx - 1]] if low_idx > 0 else -1.0
            vol_above = (
                profile[sorted_prices[high_idx + 1]]
                if high_idx < len(sorted_prices) - 1
                else -1.0
            )

            if vol_above >= vol_below:
                if high_idx < len(sorted_prices) - 1:
                    high_idx += 1
                    accumulated += profile[sorted_prices[high_idx]]
                elif low_idx > 0:
                    low_idx -= 1
                    accumulated += profile[sorted_prices[low_idx]]
                else:
                    break
            else:
                if low_idx > 0:
                    low_idx -= 1
                    accumulated += profile[sorted_prices[low_idx]]
                elif high_idx < len(sorted_prices) - 1:
                    high_idx += 1
                    accumulated += profile[sorted_prices[high_idx]]
                else:
                    break

        return sorted_prices[high_idx], sorted_prices[low_idx]

    def _find_hvn(
        self, profile: dict[float, float], sorted_prices: list[float], poc: float
    ) -> list[float]:
        if len(sorted_prices) < 3:
            return [poc]

        max_vol = max(profile.values())
        hvn: list[float] = []
        for i in range(1, len(sorted_prices) - 1):
            p = sorted_prices[i]
            vol = profile[p]
            if vol >= profile[sorted_prices[i - 1]] and vol >= profile[sorted_prices[i + 1]]:
                if vol >= max_vol * 0.15:
                    hvn.append(p)
        if poc not in hvn:
            hvn.insert(0, poc)
        return sorted(set(hvn))[:6]

    def _find_lvn(
        self, profile: dict[float, float], sorted_prices: list[float], poc: float
    ) -> list[float]:
        if len(sorted_prices) < 3:
            return []

        lvn: list[float] = []
        for i in range(1, len(sorted_prices) - 1):
            p = sorted_prices[i]
            vol = profile[p]
            if vol <= profile[sorted_prices[i - 1]] and vol <= profile[sorted_prices[i + 1]]:
                neighbor_avg = (profile[sorted_prices[i - 1]] + profile[sorted_prices[i + 1]]) / 2
                if neighbor_avg > 0 and vol <= neighbor_avg * 0.6:
                    lvn.append(p)
        return sorted(set(lvn))[:6]

    @staticmethod
    def _round_to_tick(price: float, tick_size: float) -> float:
        return round(round(price / tick_size) * tick_size, 10)
