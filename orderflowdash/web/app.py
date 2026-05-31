"""Starlette application factory."""

from __future__ import annotations

from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates

from orderflowdash.web.context import DashboardContext
from orderflowdash.web.panels import ROW_ANALYTICS, ROW_DECISION, ROW_INTEL, ROW_MAIN

WEB_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=WEB_DIR / "templates")

_context = DashboardContext()


def get_context() -> DashboardContext:
    return _context


def _chart_title(timeframe: str) -> str:
    return f"CHART ({timeframe.upper()})"


async def dashboard_page(request: Request) -> HTMLResponse:
    ctx = get_context()
    state = ctx.build_state()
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
        },
    )


async def api_state(request: Request) -> JSONResponse:
    del request
    return JSONResponse(get_context().build_state())


async def api_control(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        payload = dict(await request.form())
    if not isinstance(payload, dict):
        payload = {}
    get_context().apply_control(payload)
    return JSONResponse(get_context().build_state())


def create_app() -> Starlette:
    return Starlette(
        routes=[
            Route("/", dashboard_page, methods=["GET"]),
            Route("/api/state", api_state, methods=["GET"]),
            Route("/api/control", api_control, methods=["POST"]),
            Mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static"),
        ],
    )

app = create_app()
