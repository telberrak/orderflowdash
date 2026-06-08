"""Starlette application factory."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates
from starlette.websockets import WebSocket, WebSocketDisconnect

from orderflowdash.ui.panels.chart import CHART_SHELL_HTML
from orderflowdash.web.context import DashboardContext
from orderflowdash.web.panels import ROW_ANALYTICS, ROW_DECISION, ROW_INTEL, ROW_MAIN

WEB_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=WEB_DIR / "templates")

_NO_CACHE = {"Cache-Control": "no-store"}

_context = DashboardContext()


def get_context() -> DashboardContext:
    return _context


def _chart_title(timeframe: str) -> str:
    from orderflowdash.web.timeframes import display_timeframe

    return f"CHART ({display_timeframe(timeframe).upper()})"


async def dashboard_page(request: Request) -> HTMLResponse:
    ctx = get_context()
    ssr = await asyncio.to_thread(ctx.build_page_ssr)
    state = ssr["state"]
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "state": state,
            "row_intel": ROW_INTEL,
            "row_main": ROW_MAIN,
            "row_analytics": ROW_ANALYTICS,
            "row_decision": ROW_DECISION,
            "chart_title": _chart_title(state["timeframe"]),
            "chart_shell": CHART_SHELL_HTML,
            "chart_payload": ssr["chart_payload"],
            "auction_html": ssr["auction_html"],
            "htf_html": ssr["htf_html"],
            "acceptance_html": ssr["acceptance_html"],
            "orderflow_html": ssr["orderflow_html"],
            "behaviour_html": ssr["behaviour_html"],
            "liquidity_html": ssr["liquidity_html"],
            "rr_html": ssr["rr_html"],
            "trade_quality_html": ssr["trade_quality_html"],
            "scores_html": ssr["scores_html"],
            "decision_html": ssr["decision_html"],
            "reversal_html": ssr["reversal_html"],
            "volatility_html": ssr["volatility_html"],
            "inventory_html": ssr["inventory_html"],
            "day_type_html": ssr["day_type_html"],
            "alertes_html": ssr["alertes_html"],
            "market_internals_html": ssr["market_internals_html"],
        },
    )


async def api_chart_figure(request: Request) -> JSONResponse:
    del request
    return JSONResponse(get_context().build_chart_payload(), headers=_NO_CACHE)


async def api_partial_auction(request: Request) -> HTMLResponse:
    del request
    return HTMLResponse(get_context().build_auction_html(), headers=_NO_CACHE)


async def api_partial_htf(request: Request) -> HTMLResponse:
    del request
    return HTMLResponse(get_context().build_htf_html(), headers=_NO_CACHE)


async def api_partial_acceptance(request: Request) -> HTMLResponse:
    del request
    return HTMLResponse(get_context().build_acceptance_html(), headers=_NO_CACHE)


async def api_partial_orderflow(request: Request) -> HTMLResponse:
    del request
    return HTMLResponse(get_context().build_orderflow_html(), headers=_NO_CACHE)


async def api_partial_behaviour(request: Request) -> HTMLResponse:
    del request
    return HTMLResponse(get_context().build_behaviour_html(), headers=_NO_CACHE)


async def api_partial_liquidity(request: Request) -> HTMLResponse:
    del request
    return HTMLResponse(get_context().build_liquidity_html(), headers=_NO_CACHE)


async def api_partial_rr(request: Request) -> HTMLResponse:
    del request
    return HTMLResponse(get_context().build_rr_html(), headers=_NO_CACHE)


async def api_partial_trade_quality(request: Request) -> HTMLResponse:
    del request
    return HTMLResponse(get_context().build_trade_quality_html(), headers=_NO_CACHE)


async def api_partial_scores(request: Request) -> HTMLResponse:
    del request
    return HTMLResponse(get_context().build_scores_html(), headers=_NO_CACHE)


async def api_partial_decision(request: Request) -> HTMLResponse:
    del request
    return HTMLResponse(get_context().build_decision_html(), headers=_NO_CACHE)


async def api_partial_alerts(request: Request) -> HTMLResponse:
    del request
    return HTMLResponse(get_context().build_reversal_html(), headers=_NO_CACHE)


async def api_partial_intel_vol(request: Request) -> HTMLResponse:
    del request
    return HTMLResponse(get_context().build_volatility_html(), headers=_NO_CACHE)


async def api_partial_intel_mkt(request: Request) -> HTMLResponse:
    del request
    return HTMLResponse(get_context().build_market_internals_html(), headers=_NO_CACHE)


async def api_partial_intel_inv(request: Request) -> HTMLResponse:
    del request
    return HTMLResponse(get_context().build_inventory_html(), headers=_NO_CACHE)


async def api_partial_intel_day(request: Request) -> HTMLResponse:
    del request
    return HTMLResponse(get_context().build_day_type_html(), headers=_NO_CACHE)


async def api_partial_intel_alertes(request: Request) -> HTMLResponse:
    del request
    return HTMLResponse(get_context().build_alertes_html(), headers=_NO_CACHE)


async def api_state(request: Request) -> JSONResponse:
    del request
    return JSONResponse(get_context().build_state(quick=True), headers=_NO_CACHE)


async def api_partials_critical(request: Request) -> JSONResponse:
    del request
    return JSONResponse(get_context().build_critical_partials(), headers=_NO_CACHE)


async def api_partials_deferred(request: Request) -> JSONResponse:
    del request
    return JSONResponse(get_context().build_deferred_partials(), headers=_NO_CACHE)


async def api_control(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        payload = dict(await request.form())
    if not isinstance(payload, dict):
        payload = {}
    get_context().apply_control(payload)
    return JSONResponse(get_context().build_state(quick=True), headers=_NO_CACHE)


async def ws_live(websocket: WebSocket) -> None:
    ctx = get_context()
    await ctx.broadcaster.register(websocket)
    try:
        await ctx._live_feed.push_hydrate(websocket)
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        await ctx.broadcaster.unregister(websocket)


def create_app() -> Starlette:
    @asynccontextmanager
    async def lifespan(app: Starlette):
        del app
        loop = asyncio.get_running_loop()
        _context.broadcaster.set_loop(loop)
        yield

    return Starlette(
        lifespan=lifespan,
        routes=[
            Route("/", dashboard_page, methods=["GET"]),
            WebSocketRoute("/ws/live", ws_live),
            Route("/api/state", api_state, methods=["GET"]),
            Route("/api/partials/critical", api_partials_critical, methods=["GET"]),
            Route("/api/partials/deferred", api_partials_deferred, methods=["GET"]),
            Route("/api/chart/figure", api_chart_figure, methods=["GET"]),
            Route("/api/partial/auction", api_partial_auction, methods=["GET"]),
            Route("/api/partial/htf", api_partial_htf, methods=["GET"]),
            Route("/api/partial/acceptance", api_partial_acceptance, methods=["GET"]),
            Route("/api/partial/orderflow", api_partial_orderflow, methods=["GET"]),
            Route("/api/partial/behaviour", api_partial_behaviour, methods=["GET"]),
            Route("/api/partial/liquidity", api_partial_liquidity, methods=["GET"]),
            Route("/api/partial/rr", api_partial_rr, methods=["GET"]),
            Route("/api/partial/trade-quality", api_partial_trade_quality, methods=["GET"]),
            Route("/api/partial/scores", api_partial_scores, methods=["GET"]),
            Route("/api/partial/decision", api_partial_decision, methods=["GET"]),
            Route("/api/partial/alerts", api_partial_alerts, methods=["GET"]),
            Route("/api/partial/intel-vol", api_partial_intel_vol, methods=["GET"]),
            Route("/api/partial/intel-mkt", api_partial_intel_mkt, methods=["GET"]),
            Route("/api/partial/intel-inv", api_partial_intel_inv, methods=["GET"]),
            Route("/api/partial/intel-day", api_partial_intel_day, methods=["GET"]),
            Route("/api/partial/intel-alertes", api_partial_intel_alertes, methods=["GET"]),
            Route("/api/control", api_control, methods=["POST"]),
            Mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static"),
        ],
    )


app = create_app()
