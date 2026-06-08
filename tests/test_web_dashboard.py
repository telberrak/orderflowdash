"""Dashboard web layer tests."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from starlette.testclient import TestClient

from datetime import datetime, timezone

from orderflowdash.data.market_state import Bar, MarketSnapshot
from orderflowdash.web.app import create_app
from orderflowdash.web.panels import ALL_PANELS


def _sample_bars() -> list[Bar]:
    bars: list[Bar] = []
    for i in range(8):
        o = 5898.0 + i * 0.25
        c = o + 0.35
        bars.append(
            Bar(
                datetime(2025, 6, 2, 14, i, tzinfo=timezone.utc),
                o,
                c + 0.5,
                o - 0.25,
                c,
                1000.0,
                buy_volume=600,
                sell_volume=400,
            )
        )
    return bars


@pytest.fixture
def client() -> TestClient:
    fake_service = MagicMock()
    fake_service.connected = True
    fake_service.use_ibkr = False
    fake_service.worker_enabled = True
    fake_service.is_simulation = True
    fake_service.worker_health.running = True
    fake_service.worker_health.last_poll_at = datetime.now(timezone.utc)
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5900.5,
        timestamp=datetime(2025, 6, 2, 14, 30, tzinfo=timezone.utc),
        bars=_sample_bars(),
        buy_volume=1450.0,
        sell_volume=550.0,
        delta=900.0,
        poc=5900.0,
        vah=5904.0,
        val=5897.0,
        onh=5909.25,
        onl=5893.25,
        pdl=5885.29,
    )
    entry = MagicMock()
    entry.snapshot = snap
    entry.bundle = None
    entry.updated_at = datetime.now(timezone.utc)
    entry.version = 1
    fake_service.connection_status.return_value = (True, True)
    fake_service.set_simulation_speed = MagicMock()
    fake_service.fast_forward_simulation = MagicMock()
    fake_service.reset_instrument_state = MagicMock()
    fake_service.clear_timeframe_cache = MagicMock()
    fake_service.clear_session_cache = MagicMock()
    fake_service.get_entry.return_value = entry
    fake_service.get_snapshot.return_value = snap
    fake_service.tick_simulation.return_value = entry
    fake_service.refresh_simulation.return_value = entry
    fake_service.update_subscription = MagicMock()
    fake_service.set_simulation_playing = MagicMock()
    fake_service.reset_simulation = MagicMock()
    fake_service.tick_simulation = MagicMock(return_value=entry)
    fake_service.refresh_simulation = MagicMock(return_value=entry)
    fake_service.get_simulation_status.return_value = None
    fake_service.get_bundle.return_value = None
    fake_service.store = MagicMock()

    with patch("orderflowdash.web.context.DashboardContext._ensure_service", return_value=fake_service):
        from orderflowdash.web.app import get_context

        ctx = get_context()
        ctx._data_service = fake_service
        ctx._service_init_pending = False
        ctx._service_key = "live_127.0.0.1_7497"
        yield TestClient(create_app())


def test_dashboard_renders_all_panel_slots(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    assert "MARKET TIME" in html
    assert "btn-ff" in html
    assert "sel-speed" in html
    assert "ofdash-price-chart" in html
    assert "chart-bootstrap" in html
    assert "auction-panel" in html
    assert "CURRENT PRICE" in html
    assert "htf-panel" in html
    assert "BIAS SCORE" in html
    assert "accept-panel" in html
    assert "ABOVE VWAP" in html
    assert "beh-panel" in html
    assert "BUYER EFFORT" in html
    assert "liq-panel" in html
    assert "UPSIDE LIQUIDITY" in html
    assert "rr-panel" in html
    assert "LONG SETUP" in html
    assert "tq-panel" in html
    assert "TOTAL SCORE" in html
    assert "scores-panel" in html
    assert "LONG SCORE" in html
    assert "fd-panel" in html
    assert "CONFIDENCE" in html
    assert "rcp-panel" in html
    assert "PRIMARY BIAS" in html
    assert "PROBABILITY BY TIMEFRAME" in html
    assert "vol-panel" in html
    assert "ATR (14)" in html
    assert "inv-panel" in html
    assert "OVERNIGHT INVENTORY" in html
    assert "day-panel" in html
    assert "DAY QUALITY" in html
    assert "alt-panel" in html
    assert "ALERTES" in html
    assert "mkt-panel" in html
    assert "INTERNALS BIAS" in html
    for panel in ALL_PANELS:
        assert f'data-panel="{panel.panel_id}"' in html


def test_api_chart_figure(client: TestClient) -> None:
    response = client.get("/api/chart/figure")
    assert response.status_code == 200
    data = response.json()
    assert data["symbol_label"] == "ES · 5m · NY OPEN · LIVE"
    assert data["chart_key"] == "ES:5m:NY OPEN:LIVE"
    assert "figure" in data
    assert "data" in data["figure"]


def test_api_partial_auction(client: TestClient) -> None:
    response = client.get("/api/partial/auction")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    html = response.text
    assert "auction-panel" in html
    assert "5900.50" in html
    assert "POC" in html


def test_api_partial_htf(client: TestClient) -> None:
    response = client.get("/api/partial/htf")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    html = response.text
    assert "htf-panel" in html
    assert "TIMEFRAME" in html
    assert "BIAS SCORE" in html
    assert "DAILY" in html


def test_api_partial_acceptance(client: TestClient) -> None:
    response = client.get("/api/partial/acceptance")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    html = response.text
    assert "accept-panel" in html
    assert "ABOVE VWAP" in html
    assert "LATEST BREAK" in html


def test_api_partial_orderflow(client: TestClient) -> None:
    response = client.get("/api/partial/orderflow")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    html = response.text
    assert "of-panel" in html
    assert "BUY VOLUME" in html
    assert "CONTROL" in html
    assert "seg-bar" in html


def test_api_partial_behaviour(client: TestClient) -> None:
    response = client.get("/api/partial/behaviour")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    html = response.text
    assert "beh-panel" in html
    assert "BUYER EFFORT" in html
    assert "CURRENT BEHAVIOUR" in html


def test_api_partial_liquidity(client: TestClient) -> None:
    response = client.get("/api/partial/liquidity")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    html = response.text
    assert "liq-panel" in html
    assert "UPSIDE LIQUIDITY" in html
    assert "DOWNSIDE LIQUIDITY" in html


def test_api_partial_rr(client: TestClient) -> None:
    response = client.get("/api/partial/rr")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    html = response.text
    assert "rr-panel" in html
    assert "LONG SETUP" in html
    assert "SHORT SETUP" in html
    assert "R:R" in html


def test_api_partial_trade_quality(client: TestClient) -> None:
    response = client.get("/api/partial/trade-quality")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    html = response.text
    assert "tq-panel" in html
    assert "LOCATION" in html
    assert "TOTAL SCORE" in html


def test_api_partial_scores(client: TestClient) -> None:
    response = client.get("/api/partial/scores")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    html = response.text
    assert "scores-panel" in html
    assert "LONG SCORE" in html
    assert "EDGE" in html


def test_api_partial_decision(client: TestClient) -> None:
    response = client.get("/api/partial/decision")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    html = response.text
    assert "fd-panel" in html
    assert "CONFIDENCE" in html


def test_api_partial_alerts(client: TestClient) -> None:
    response = client.get("/api/partial/alerts")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    html = response.text
    assert "rcp-panel" in html
    assert "PRIMARY BIAS" in html
    assert "PROBABILITY BY TIMEFRAME" in html
    assert "OFD PROB ENGINE v2.0" in html


def test_api_partial_intel_vol(client: TestClient) -> None:
    response = client.get("/api/partial/intel-vol")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    html = response.text
    assert "vol-panel" in html
    assert "ATR (14)" in html
    assert "VOLATILITY STATE" in html


def test_api_partial_intel_inv(client: TestClient) -> None:
    response = client.get("/api/partial/intel-inv")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    html = response.text
    assert "inv-panel" in html
    assert "OVERNIGHT INVENTORY" in html
    assert "LIKELY MOTIVE" in html


def test_api_partial_intel_day(client: TestClient) -> None:
    response = client.get("/api/partial/intel-day")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    html = response.text
    assert "day-panel" in html
    assert "DAY QUALITY" in html
    assert "BALANCE STATUS" in html


def test_api_partial_intel_mkt(client: TestClient) -> None:
    response = client.get("/api/partial/intel-mkt")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    html = response.text
    assert "mkt-panel" in html
    assert "SPY" in html
    assert "INTERNALS BIAS" in html


def test_api_partial_intel_alertes(client: TestClient) -> None:
    response = client.get("/api/partial/intel-alertes")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    html = response.text
    assert "alt-panel" in html
    assert "alt-row" in html


def test_dashboard_has_four_main_row_columns(client: TestClient) -> None:
    html = client.get("/").text
    assert html.count('class="row-main"') == 1
    assert html.count('data-panel="chart"') == 1
    assert html.count('data-panel="auction"') == 1
    assert html.count('data-panel="htf"') == 1
    assert html.count('data-panel="acceptance"') == 1


def test_api_state_json(client: TestClient) -> None:
    response = client.get("/api/state")
    assert response.status_code == 200
    data = response.json()
    assert data["symbol"] == "ES"
    assert data["timeframe"] == "5m"
    assert "meta" in data
    assert data["meta"]["tick_size"] == 0.25
    assert data["connection_label"] in ("CONNECTED", "DISCONNECTED", "CONNECTED - NO DATA")
    assert data["worker_label"] in ("OK", "LAGGING", "STOPPED")
    assert "market_time" in data


def test_ws_live_hydrates(client: TestClient) -> None:
    with client.websocket_connect("/ws/live") as ws:
        system = ws.receive_json()
        assert system["type"] == "system"
        assert system["symbol"] == "ES"
        chart = ws.receive_json()
        assert chart["type"] == "chart"
        assert "figure" in chart


def test_api_control_changes_symbol(client: TestClient) -> None:
    response = client.post(
        "/api/control",
        json={"action": "update", "symbol": "NQ", "timeframe": "5m", "session": "NY Open"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["symbol"] == "NQ"
    assert data["meta"]["symbol"] == "NQ"


def test_api_control_simulation_mode(client: TestClient) -> None:
    live_resp = client.post("/api/control", json={"action": "set_live"})
    assert live_resp.status_code == 200
    live_data = live_resp.json()
    assert live_data["data_mode"] == "live"
    assert live_data["data_label"] == "LIVE"
    assert live_data["connection_label"] in ("CONNECTING", "CONNECTED", "CONNECTED - NO DATA")

    data = client.get("/api/state").json()
    assert data["data_mode"] == "live"
    assert data["data_label"] == "LIVE"

    client.post("/api/control", json={"action": "set_simulation"})
    data = client.get("/api/state").json()
    assert data["data_mode"] == "simulation"
