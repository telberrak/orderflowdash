"""Chart panel — Plotly via JSON + client-side Plotly.react."""

from __future__ import annotations

from orderflowdash.data.market_state import Bar, MarketSnapshot
from orderflowdash.models.instrument_metadata import InstrumentMetadata
from orderflowdash.ui import format as F
from orderflowdash.ui.charts import (
    build_price_chart,
    chart_figure_to_dict,
    latest_trade_price,
    sync_forming_bar,
)


def _ohlc_line(bars: list[Bar], latest_price: float) -> tuple[str, str]:
    if not bars:
        return F.NAN, "neutral"
    last = bars[-1]
    ref = bars[-2].close if len(bars) > 1 else last.open
    chg = latest_price - ref
    pct = (chg / ref * 100) if ref else 0.0
    cls = "bull" if chg >= 0 else "bear"
    sign = "+" if chg >= 0 else ""
    parts = (
        f"O: {last.open:.2f} H: {last.high:.2f} L: {last.low:.2f} C: {latest_price:.2f} "
        f"{latest_price:.2f} {sign}{chg:.2f} ({sign}{pct:.2f}%)"
    )
    return parts, cls


def build_chart_payload(
    snapshot: MarketSnapshot,
    meta: InstrumentMetadata,
    timeframe: str,
    *,
    session: str = "NY OPEN",
    data_mode: str = "SIMULATION",
    chart_type: str = "Candlestick",
    embed_height: int = 200,
) -> dict:
    tf_label = timeframe.lower()
    latest_price = latest_trade_price(snapshot)
    latest_price = meta.round_to_tick(latest_price)
    bars = sync_forming_bar(snapshot.bars, latest_price, meta)
    ohlc, ohlc_cls = _ohlc_line(bars, latest_price)

    mode_label = data_mode.upper()
    session_label = session.upper()

    chart_key = f"{snapshot.symbol}:{timeframe}:{session_label}:{mode_label}"

    fig = build_price_chart(
        bars,
        tick_size=meta.tick_size,
        chart_type=chart_type,
        poc=snapshot.poc,
        vah=snapshot.vah,
        val=snapshot.val,
        onh=snapshot.onh,
        onl=snapshot.onl,
        pdh=snapshot.pdh,
        pdl=snapshot.pdl,
        session_high=snapshot.session_high,
        session_low=snapshot.session_low,
        current_price=latest_price,
        embed_height=embed_height,
    )
    return {
        "chart_key": chart_key,
        "symbol_label": f"{snapshot.symbol} · {tf_label} · {session_label} · {mode_label}",
        "ohlc": ohlc,
        "ohlc_class": ohlc_cls,
        "latest_price": latest_price,
        "figure": chart_figure_to_dict(fig),
    }


CHART_SHELL_HTML = (
    '<div class="chart-panel">'
    '<div class="chart-subhead">'
    '<span class="chart-symbol" id="chart-symbol"></span>'
    '<span class="chart-ohlc" id="chart-ohlc"></span>'
    "</div>"
    '<div class="chart-embed">'
    '<div id="ofdash-price-chart" class="chart-plot"></div>'
    "</div>"
    "</div>"
)
