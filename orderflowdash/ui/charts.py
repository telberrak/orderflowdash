"""Plotly price chart for the CHART panel."""

from __future__ import annotations

import math
from dataclasses import replace

import plotly.graph_objects as go

from orderflowdash.data.market_state import Bar, MarketSnapshot
from orderflowdash.models.instrument_metadata import InstrumentMetadata
from orderflowdash.ui import theme

MAX_BARS = 120
PLOTLY_CONFIG = {
    "displayModeBar": False,
    "displaylogo": False,
    "responsive": True,
}
CROSSHAIR = dict(
    showspikes=True,
    spikemode="across+toaxis",
    spikesnap="cursor",
    spikecolor=theme.YELLOW,
    spikethickness=1,
    spikedash="solid",
)

LEVEL_STYLE: list[tuple[str, str, str]] = [
    ("ONH", theme.RED, "dot"),
    ("ONL", theme.CYAN, "dot"),
    ("PDH", theme.RED, "dot"),
    ("PDL", theme.CYAN, "dot"),
    ("VAH", theme.RED, "dot"),
    ("VAL", theme.CYAN, "dot"),
    ("POC", theme.AMBER, "dot"),
    ("Session High", theme.RED, "dot"),
    ("Session Low", theme.CYAN, "dot"),
]


def latest_trade_price(snapshot: MarketSnapshot) -> float:
    if snapshot.recent_ticks:
        return snapshot.recent_ticks[-1].price
    return snapshot.current_price


def valid_level(value: float | None) -> bool:
    if value is None:
        return False
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def sync_forming_bar(
    bars: list[Bar],
    latest_price: float,
    meta: InstrumentMetadata,
) -> list[Bar]:
    if not bars:
        return []
    price = meta.round_to_tick(latest_price)
    last = bars[-1]
    updated = replace(
        last,
        high=meta.round_to_tick(max(last.high, price)),
        low=meta.round_to_tick(min(last.low, price)),
        close=price,
    )
    return [*bars[:-1], updated]


def vwap_series(bars: list[Bar]) -> list[float]:
    """Session VWAP line using typical price × volume per bar."""
    cum_pv = 0.0
    cum_vol = 0.0
    out: list[float] = []
    for bar in bars:
        typical = (bar.high + bar.low + bar.close) / 3.0
        cum_pv += typical * bar.volume
        cum_vol += bar.volume
        out.append(cum_pv / cum_vol if cum_vol else bar.close)
    return out


def vwap_for_display_bars(all_bars: list[Bar], display_bars: list[Bar]) -> list[float]:
    if not all_bars or not display_bars:
        return []
    full = vwap_series(all_bars)
    by_ts = {bar.timestamp: value for bar, value in zip(all_bars, full)}
    return [by_ts[bar.timestamp] for bar in display_bars]


def _trim_bars(bars: list[Bar], limit: int = MAX_BARS) -> list[Bar]:
    return bars[-limit:] if len(bars) > limit else bars


def _tick_decimals(tick_size: float) -> int:
    text = f"{tick_size:.10f}".rstrip("0")
    if "." not in text:
        return 0
    return len(text.split(".")[-1])


def _merge_chart_levels(
    levels: list[tuple[float, str, str, str]],
    tick_size: float,
) -> list[tuple[float, str, str, str]]:
    if not levels:
        return []
    merge_dist = tick_size * 2
    kept: list[tuple[float, str, str, str]] = []
    for level in levels:
        price = level[0]
        if any(abs(price - existing[0]) <= merge_dist for existing in kept):
            continue
        kept.append(level)
    return kept


def chart_figure_to_dict(fig: go.Figure) -> dict:
    import json

    return json.loads(fig.to_json())


def build_price_chart(
    bars: list[Bar],
    *,
    tick_size: float = 0.25,
    chart_type: str = "Candlestick",
    poc: float | None = None,
    vah: float | None = None,
    val: float | None = None,
    onh: float | None = None,
    onl: float | None = None,
    pdh: float | None = None,
    pdl: float | None = None,
    session_high: float | None = None,
    session_low: float | None = None,
    current_price: float | None = None,
    embed_height: int = 200,
) -> go.Figure:
    all_bars = bars
    bars = _trim_bars(bars)
    if not bars:
        fig = go.Figure()
        fig.update_layout(
            paper_bgcolor=theme.PANEL_BG,
            plot_bgcolor=theme.PANEL_BG,
            margin=dict(l=4, r=72, t=4, b=28),
            autosize=True,
            xaxis=dict(visible=False),
            yaxis=dict(visible=False),
            annotations=[
                dict(
                    text="No bar data",
                    xref="paper",
                    yref="paper",
                    x=0.5,
                    y=0.5,
                    showarrow=False,
                    font=dict(color=theme.MUTED, size=11),
                )
            ],
        )
        return fig

    times = [b.timestamp for b in bars]
    price = current_price if current_price is not None else bars[-1].close

    fig = go.Figure()
    if chart_type == "Line":
        fig.add_trace(
            go.Scatter(
                x=times,
                y=[b.close for b in bars],
                mode="lines",
                line=dict(color=theme.CYAN, width=1.2),
                name="Close",
                hovertemplate="%{y:.2f}<extra></extra>",
            )
        )
    else:
        fig.add_trace(
            go.Candlestick(
                x=times,
                open=[b.open for b in bars],
                high=[b.high for b in bars],
                low=[b.low for b in bars],
                close=[b.close for b in bars],
                increasing_line_color=theme.GREEN,
                increasing_fillcolor=theme.GREEN,
                decreasing_line_color=theme.RED,
                decreasing_fillcolor=theme.RED,
                name="Price",
            )
        )

    vwap_line = vwap_for_display_bars(all_bars, bars)
    if vwap_line:
        fig.add_trace(
            go.Scatter(
                x=times,
                y=vwap_line,
                mode="lines",
                line=dict(color=theme.WHITE, width=1),
                name="VWAP",
                hovertemplate="VWAP %{y:.2f}<extra></extra>",
            )
        )
        fig.add_annotation(
            x=1.01,
            xref="paper",
            y=vwap_line[-1],
            yref="y",
            text=f"VWAP {vwap_line[-1]:.2f}",
            showarrow=False,
            xanchor="left",
            font=dict(size=9, color=theme.WHITE),
            bgcolor=theme.BG,
            borderpad=1,
        )

    level_values = {
        "ONH": onh,
        "ONL": onl,
        "PDH": pdh,
        "PDL": pdl,
        "VAH": vah,
        "VAL": val,
        "POC": poc,
        "Session High": session_high,
        "Session Low": session_low,
    }
    styled_levels: list[tuple[float, str, str, str]] = []
    for label, color, dash in LEVEL_STYLE:
        raw = level_values.get(label)
        if not valid_level(raw):
            continue
        styled_levels.append((float(raw), color, label, dash))

    y_lo = min(b.low for b in bars)
    y_hi = max(b.high for b in bars)
    y_pad = max(tick_size * 12, (y_hi - y_lo) * 0.08, abs(price - y_hi), abs(y_lo - price))
    view_lo = min(y_lo, price) - y_pad
    view_hi = max(y_hi, price) + y_pad

    for level, color, label, dash in _merge_chart_levels(styled_levels, tick_size):
        if level < view_lo - y_pad or level > view_hi + y_pad:
            continue
        fig.add_hline(y=level, line=dict(color=color, width=1, dash=dash))
        fig.add_annotation(
            x=1.01,
            xref="paper",
            y=level,
            yref="y",
            text=f"{label} {level:.2f}",
            showarrow=False,
            xanchor="left",
            font=dict(size=9, color=color),
            bgcolor=theme.BG,
            borderpad=1,
        )

    chg = price - bars[-1].open
    pct = (chg / bars[-1].open * 100) if bars[-1].open else 0.0
    badge_color = theme.GREEN if chg >= 0 else theme.RED
    fig.add_annotation(
        x=1.01,
        xref="paper",
        y=price,
        yref="y",
        text=f"{price:.2f}",
        showarrow=False,
        xanchor="left",
        font=dict(size=10, color=theme.BG),
        bgcolor=badge_color,
        bordercolor=badge_color,
        borderwidth=1,
        borderpad=3,
    )

    decimals = _tick_decimals(tick_size)
    tick_format = f".{decimals}f" if decimals else ".0f"
    xaxis = dict(
        showgrid=True,
        gridcolor=theme.GRID,
        zeroline=False,
        tickfont=dict(color=theme.LABEL, size=9),
        linecolor=theme.GRID,
        rangeslider=dict(visible=False),
        **CROSSHAIR,
    )
    yaxis = dict(
        side="right",
        showgrid=True,
        gridcolor=theme.GRID,
        zeroline=False,
        tickfont=dict(color=theme.LABEL, size=9),
        linecolor=theme.GRID,
        tickformat=tick_format,
        dtick=tick_size,
        range=[view_lo, view_hi],
        autorange=False,
        **CROSSHAIR,
    )

    fig.update_layout(
        paper_bgcolor=theme.PANEL_BG,
        plot_bgcolor=theme.PANEL_BG,
        font=dict(family="JetBrains Mono, Consolas, monospace", color=theme.WHITE, size=10),
        margin=dict(l=4, r=78, t=4, b=28),
        autosize=True,
        showlegend=False,
        hovermode="x unified",
        dragmode="pan",
        xaxis=xaxis,
        yaxis=yaxis,
    )
    fig.update_xaxes(showspikes=True, spikecolor=theme.YELLOW)
    fig.update_yaxes(showspikes=True, spikecolor=theme.YELLOW)
    return fig
