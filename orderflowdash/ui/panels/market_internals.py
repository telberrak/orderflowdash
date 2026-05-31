"""Market internals intel panel — SPY, VIX, TICK, ADD, bias."""

from __future__ import annotations

from orderflowdash.engines.market_internals_engine import (
    InternalsBias,
    MarketInternalsResult,
    MetricReading,
)
from orderflowdash.models.market_internals_feed import InternalsSource
from orderflowdash.ui import format as F


def _fmt_pct(reading: MetricReading) -> str:
    if reading.value is None or reading.source == InternalsSource.UNAVAILABLE:
        return F.NAN
    value = float(reading.value)
    sign = "+" if value >= 0 else ""
    text = f"{sign}{value:.2f}%"
    if reading.source == InternalsSource.SIMULATED:
        return f"{text} SIM"
    return text


def _fmt_signed_int(reading: MetricReading) -> str:
    if reading.value is None or reading.source == InternalsSource.UNAVAILABLE:
        return F.NAN
    value = int(reading.value)
    sign = "+" if value >= 0 else ""
    text = f"{sign}{abs(value):,}"
    if reading.source == InternalsSource.SIMULATED:
        return f"{text} SIM"
    return text


def _pct_cls(reading: MetricReading, *, inverse: bool = False) -> str:
    if reading.value is None or reading.source == InternalsSource.UNAVAILABLE:
        return "neutral"
    value = float(reading.value)
    if inverse:
        if value < 0:
            return "bull"
        if value > 0:
            return "bear"
        return "neutral"
    if value > 0:
        return "bull"
    if value < 0:
        return "bear"
    return "neutral"


def _signed_cls(reading: MetricReading) -> str:
    if reading.value is None or reading.source == InternalsSource.UNAVAILABLE:
        return "neutral"
    value = int(reading.value)
    if value > 0:
        return "bull"
    if value < 0:
        return "bear"
    return "neutral"


def _bias_cls(bias: InternalsBias) -> str:
    if bias == InternalsBias.BULLISH:
        return "bull"
    if bias == InternalsBias.BEARISH:
        return "bear"
    return "neutral"


def _row(label: str, value: str, cls: str = "neutral", *, bias_row: bool = False) -> str:
    if bias_row:
        return (
            f'<div class="mkt-row mkt-bias-row">'
            f'<span class="mkt-lbl {cls}">{F.esc(label)}</span>'
            f'<span class="mkt-val {cls}">{F.esc(value)}</span>'
            f"</div>"
        )
    return (
        f'<div class="mkt-row">'
        f"<span>{F.esc(label)}</span>"
        f'<span class="mkt-val {cls}">{F.esc(value)}</span>'
        f"</div>"
    )


def render_market_internals_panel(result: MarketInternalsResult) -> str:
    bias_cls = _bias_cls(result.internals_bias)
    rows = [
        _row(result.equity_label, _fmt_pct(result.equity), _pct_cls(result.equity)),
        _row("VIX", _fmt_pct(result.vix), _pct_cls(result.vix, inverse=True)),
        _row("TICK", _fmt_signed_int(result.tick_metric), _signed_cls(result.tick_metric)),
        _row("ADD", _fmt_signed_int(result.add_metric), _signed_cls(result.add_metric)),
        _row(
            "INTERNALS BIAS",
            result.internals_bias.value,
            bias_cls,
            bias_row=True,
        ),
    ]
    footer = ""
    if result.simulated:
        footer = '<div class="mkt-sim-note">SIMULATED DATA</div>'
    elif result.replayed:
        footer = '<div class="mkt-sim-note replayed">REPLAYED DATA</div>'
    return f'<div class="mkt-panel">{"".join(rows)}{footer}</div>'
