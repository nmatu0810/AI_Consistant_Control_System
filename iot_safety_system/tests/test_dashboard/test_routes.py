"""
test_routes.py â€” Flask test client: /api/* Ä‘á»c tá»« RAM mock, khÃ´ng cháº¡m DB hay UART.

Quy táº¯c: Mock StateManager, DBManager, CommandDispatcher â€” khÃ´ng cháº¡y uart_thread.
"""
import sys
import os
import json
import pytest
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../src/edge_gateway"))

from flask import Flask
from flask_cors import CORS
from web.routes import api_bp
from core.state_manager import StateManager


# -------------------------------------------------------------------- #
# Fixtures                                                              #
# -------------------------------------------------------------------- #

def _make_app(state, db=None, dispatcher=None):
    app = Flask(__name__)
    CORS(app)
    app.config["TESTING"]            = True
    app.config["STATE_MANAGER"]      = state
    app.config["DB_MANAGER"]         = db or MagicMock()
    app.config["COMMAND_DISPATCHER"] = dispatcher or MagicMock()
    app.config["UART_THREAD"]        = MagicMock()
    app.register_blueprint(api_bp)
    return app


@pytest.fixture
def empty_state():
    """StateManager chÆ°a nháº­n báº¥t ká»³ dá»¯ liá»‡u nÃ o."""
    return StateManager()


@pytest.fixture
def ready_state():
    """StateManager Ä‘Ã£ cÃ³ dá»¯ liá»‡u."""
    state = StateManager()
    state.update_sensor_data({
        "timestamp":   "2026-03-25T10:00:00",
        "temperature": 25.3,
        "humidity":    60.1,
        "co2_ppm":     412,
        "light_raw":   2048,
        "fan_duty":    75,
        "led_status":  0,
    })
    return state


# -------------------------------------------------------------------- #
# GET /api/data                                                         #
# -------------------------------------------------------------------- #

class TestGetData:
    def test_returns_503_when_no_uart_data(self, empty_state):
        """503 khi chÆ°a nháº­n Ä‘Æ°á»£c báº¥t ká»³ frame UART nÃ o."""
        client = _make_app(empty_state).test_client()
        resp = client.get("/api/data")
        assert resp.status_code == 503
        body = resp.get_json()
        assert body["error"] == "sensor_not_ready"

    def test_returns_200_with_data_when_ready(self, ready_state):
        """200 vá»›i JSON Ä‘Ãºng cáº¥u trÃºc khi cÃ³ dá»¯ liá»‡u."""
        client = _make_app(ready_state).test_client()
        resp = client.get("/api/data")
        assert resp.status_code == 200
        body = resp.get_json()
        assert "sensor_data" in body
        assert body["sensor_data"]["temperature"] == pytest.approx(25.3)
        assert body["sensor_data"]["co2_ppm"]     == 412

    def test_response_has_all_required_keys(self, ready_state):
        client = _make_app(ready_state).test_client()
        body = client.get("/api/data").get_json()
        for key in ("timestamp", "system_mode", "sensor_data",
                    "current_actuators", "ai_prediction"):
            assert key in body


# -------------------------------------------------------------------- #
# POST /api/mode                                                        #
# -------------------------------------------------------------------- #

class TestSetMode:
    def test_switch_to_manual(self, ready_state):
        client = _make_app(ready_state).test_client()
        resp = client.post("/api/mode",
                           data=json.dumps({"mode": "MANUAL"}),
                           content_type="application/json")
        assert resp.status_code == 200
        assert ready_state.get_mode() == "MANUAL"

    def test_switch_to_auto(self, ready_state):
        ready_state.set_mode("MANUAL")
        client = _make_app(ready_state).test_client()
        resp = client.post("/api/mode",
                           data=json.dumps({"mode": "AUTO"}),
                           content_type="application/json")
        assert resp.status_code == 200
        assert ready_state.get_mode() == "AUTO"

    def test_invalid_mode_returns_400(self, ready_state):
        client = _make_app(ready_state).test_client()
        resp = client.post("/api/mode",
                           data=json.dumps({"mode": "TURBO"}),
                           content_type="application/json")
        assert resp.status_code == 400


# -------------------------------------------------------------------- #
# POST /api/command                                                     #
# -------------------------------------------------------------------- #

class TestSendCommand:
    def _manual_client(self, ready_state, dispatcher=None):
        ready_state.set_mode("MANUAL")
        return _make_app(ready_state, dispatcher=dispatcher).test_client()

    def test_returns_403_in_auto_mode(self, ready_state):
        """403 khi AI Ä‘ang náº¯m quyá»n Ä‘iá»u khiá»ƒn."""
        client = _make_app(ready_state).test_client()  # mode = AUTO
        resp = client.post("/api/command",
                           data=json.dumps({"action": "SET_FAN", "value": 80}),
                           content_type="application/json")
        assert resp.status_code == 403

    def test_valid_set_fan_returns_200(self, ready_state):
        client = self._manual_client(ready_state)
        resp = client.post("/api/command",
                           data=json.dumps({"action": "SET_FAN", "value": 80}),
                           content_type="application/json")
        assert resp.status_code == 200

    def test_fan_value_out_of_range_returns_400(self, ready_state):
        client = self._manual_client(ready_state)
        for bad_val in [-1, 101, 200]:
            resp = client.post("/api/command",
                               data=json.dumps({"action": "SET_FAN", "value": bad_val}),
                               content_type="application/json")
            assert resp.status_code == 400, f"Expected 400 for value={bad_val}"

    def test_led_valid_values(self, ready_state):
        client = self._manual_client(ready_state)
        for val in (0, 1):
            resp = client.post("/api/command",
                               data=json.dumps({"action": "SET_LED", "value": val}),
                               content_type="application/json")
            assert resp.status_code == 200

    def test_led_invalid_value_returns_400(self, ready_state):
        client = self._manual_client(ready_state)
        resp = client.post("/api/command",
                           data=json.dumps({"action": "SET_LED", "value": 2}),
                           content_type="application/json")
        assert resp.status_code == 400

    def test_set_temp_valid(self, ready_state):
        client = self._manual_client(ready_state)
        resp = client.post("/api/command",
                           data=json.dumps({"action": "SET_TEMP", "value": 28.5}),
                           content_type="application/json")
        assert resp.status_code == 200

    def test_set_temp_out_of_range_returns_400(self, ready_state):
        client = self._manual_client(ready_state)
        for bad in (5.0, 70.0):
            resp = client.post("/api/command",
                               data=json.dumps({"action": "SET_TEMP", "value": bad}),
                               content_type="application/json")
            assert resp.status_code == 400

    def test_unknown_action_returns_400(self, ready_state):
        client = self._manual_client(ready_state)
        resp = client.post("/api/command",
                           data=json.dumps({"action": "FAN_ON", "value": 80}),
                           content_type="application/json")
        assert resp.status_code == 400

    def test_503_when_uart_disconnected(self, empty_state):
        """503 khi ESP32 khÃ´ng káº¿t ná»‘i."""
        empty_state.set_mode("MANUAL")
        client = _make_app(empty_state).test_client()
        resp = client.post("/api/command",
                           data=json.dumps({"action": "SET_FAN", "value": 50}),
                           content_type="application/json")
        assert resp.status_code == 503


# -------------------------------------------------------------------- #
# GET /api/status                                                       #
# -------------------------------------------------------------------- #

class TestGetStatus:
    def test_status_returns_200(self, ready_state):
        mock_db = MagicMock()
        mock_db.get_db_size_mb.return_value = 1.5
        client = _make_app(ready_state, db=mock_db).test_client()
        resp = client.get("/api/status")
        assert resp.status_code == 200
        body = resp.get_json()
        assert "uart_connected" in body
        assert "ai_sliding_window_ready" in body
        assert "uptime_seconds" in body
