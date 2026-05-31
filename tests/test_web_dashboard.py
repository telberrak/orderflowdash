"""Dashboard web layer tests."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from starlette.testclient import TestClient

from orderflowdash.web.app import create_app
from orderflowdash.web.panels import ALL_PANELS


@pytest.fixture
def client() -> TestClient:
    fake_service = MagicMock()
    fake_service.connected = True
    fake_service.worker_enabled = True
    fake_service.is_simulation = True
    fake_service.worker_health.running = True
    fake_service.worker_health.last_error = None
    fake_service.get_entry.return_value = None
    fake_service.update_subscription = MagicMock()
    fake_service.set_simulation_playing = MagicMock()
    fake_service.reset_simulation = MagicMock()
    fake_service.tick_simulation = MagicMock()
    fake_service.refresh_simulation = MagicMock()

    with patch("orderflowdash.web.context.DashboardContext._ensure_service", return_value=fake_service):
        yield TestClient(create_app())


def test_dashboard_renders_all_panel_slots(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    assert "ORDERFLOWDASH" in html
    for panel in ALL_PANELS:
        assert f'data-panel="{panel.panel_id}"' in html
        assert panel.title in html or panel.panel_id == "chart"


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
    assert "uptime" in data
    assert "time_et" in data


def test_api_control_changes_symbol(client: TestClient) -> None:
    response = client.post(
        "/api/control",
        json={"action": "update", "symbol": "NQ", "timeframe": "5m", "session": "NY OPEN"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["symbol"] == "NQ"
    assert data["meta"]["symbol"] == "NQ"


def test_api_control_simulation_mode(client: TestClient) -> None:
    client.post("/api/control", json={"action": "set_live"})
    data = client.get("/api/state").json()
    assert data["data_mode"] == "live"
    assert data["data_label"] == "LIVE"

    client.post("/api/control", json={"action": "set_simulation"})
    data = client.get("/api/state").json()
    assert data["data_mode"] == "simulation"
