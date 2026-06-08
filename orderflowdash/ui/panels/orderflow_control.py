"""Order Flow Control panel — volume metrics + buyer/seller control."""

from __future__ import annotations

from orderflowdash.data.market_state import ControlState, MarketSnapshot
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.ui import format as F

SEGMENTS = 10


def _fmt_int(value: float) -> str:
    return f"{int(round(value)):,}"


def _fmt_signed_int(value: float) -> str:
    sign = "+" if value >= 0 else "-"
    return f"{sign}{abs(int(round(value))):,}"


def _signed_cls(value: float) -> str:
    if value > 0:
        return "bull"
    if value < 0:
        return "bear"
    return "neutral"


def _control_cls(state: ControlState) -> str:
    if state in (ControlState.STRONG_BUYERS, ControlState.WEAK_BUYERS):
        return "bull"
    if state in (ControlState.STRONG_SELLERS, ControlState.WEAK_SELLERS):
        return "bear"
    return "neutral"


def _seg_bar(pct: float, fill_cls: str) -> str:
    filled = max(0, min(SEGMENTS, round(pct / (100 / SEGMENTS))))
    blocks = []
    for i in range(SEGMENTS):
        cls = fill_cls if i < filled else "seg-empty"
        blocks.append(f'<span class="seg-block {cls}"></span>')
    return f'<span class="seg-bar">{"".join(blocks)}</span>'


def _delta_trend(metrics: OrderFlowMetrics) -> tuple[str, str]:
    trend = metrics.delta_trend
    if trend == "RISING":
        return trend, "bull"
    if trend == "FALLING":
        return trend, "bear"
    return "FLAT", "neutral"


def _volume_trend(metrics: OrderFlowMetrics) -> tuple[str, str]:
    trend = metrics.volume_trend
    if trend == "RISING":
        return trend, "bull"
    if trend == "FALLING":
        return trend, "bear"
    return "FLAT", "neutral"


def _imbalance(metrics: OrderFlowMetrics) -> tuple[str, str]:
    if metrics.buyer_control_pct >= 55:
        return "BUY SIDE", "bull"
    if metrics.seller_control_pct >= 55:
        return "SELL SIDE", "bear"
    return "BALANCED", "neutral"


def _metric_row(label: str, value: str, cls: str = "neutral") -> str:
    return (
        f'<div class="of-row">'
        f"<span>{F.esc(label)}</span>"
        f'<span class="of-val {cls}">{F.esc(value)}</span>'
        f"</div>"
    )


def _bar_row(label: str, pct: float, pct_cls: str, fill_cls: str) -> str:
    return (
        f'<div class="of-bar-row">'
        f"<span>{F.esc(label)}</span>"
        f'<span class="of-bar-line">'
        f'<span class="of-val {pct_cls}">{pct:.0f}%</span>'
        f"{_seg_bar(pct, fill_cls)}"
        f"</span>"
        f"</div>"
    )


def render_orderflow_panel(metrics: OrderFlowMetrics, snapshot: MarketSnapshot) -> str:
    total = metrics.buy_volume + metrics.sell_volume
    delta_cls = _signed_cls(metrics.delta)
    cum_cls = _signed_cls(metrics.cumulative_delta)
    control_cls = _control_cls(metrics.control_state)
    delta_trend, delta_trend_cls = _delta_trend(metrics)
    vol_trend, vol_trend_cls = _volume_trend(metrics)
    imbalance, imbalance_cls = _imbalance(metrics)

    left = (
        _metric_row("BUY VOLUME", _fmt_int(metrics.buy_volume))
        + _metric_row("SELL VOLUME", _fmt_int(metrics.sell_volume), "bear")
        + _metric_row(f"DELTA ({snapshot.timeframe.upper()} BAR)", _fmt_signed_int(metrics.delta), delta_cls)
        + _metric_row(f"CUM DELTA ({snapshot.timeframe.upper()})", _fmt_signed_int(metrics.cumulative_delta), cum_cls)
        + _metric_row("TOTAL VOLUME", _fmt_int(total))
        + _metric_row("TRADES", _fmt_int(metrics.trade_count))
        + _metric_row("AVG TRADE SIZE", f"{metrics.avg_trade_size:.1f}")
    )

    right = (
        _bar_row("BUYERS", metrics.buyer_control_pct, "neutral", "seg-bull")
        + _bar_row("SELLERS", metrics.seller_control_pct, "bear", "seg-bear")
        + _metric_row("CONTROL", metrics.control_state.value.upper(), control_cls)
        + _metric_row("DELTA TREND", delta_trend, delta_trend_cls)
        + _metric_row("VOLUME TREND", vol_trend, vol_trend_cls)
        + _metric_row("IMBALANCE", imbalance, imbalance_cls)
    )

    return (
        '<div class="of-panel">'
        f'<div class="of-col of-col-metrics">{left}</div>'
        '<div class="of-col-divider"></div>'
        f'<div class="of-col of-col-control">{right}</div>'
        "</div>"
    )
