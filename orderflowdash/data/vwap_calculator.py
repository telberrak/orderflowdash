from __future__ import annotations


def compute_vwap(bars: list) -> float | None:
    """Session VWAP from bar typical price × volume."""
    if not bars:
        return None

    cum_pv = 0.0
    cum_vol = 0.0
    for bar in bars:
        typical = (bar.high + bar.low + bar.close) / 3.0
        cum_pv += typical * bar.volume
        cum_vol += bar.volume

    if cum_vol <= 0:
        return None
    return cum_pv / cum_vol


def compute_vwap_from_ticks(ticks: list) -> float | None:
    if not ticks:
        return None

    cum_pv = 0.0
    cum_vol = 0.0
    for tick in ticks:
        cum_pv += tick.price * tick.size
        cum_vol += tick.size

    if cum_vol <= 0:
        return None
    return cum_pv / cum_vol
