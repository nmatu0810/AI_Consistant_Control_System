"""
routes.py — Flask REST API endpoints.

Quy tắc bắt buộc:
- Chỉ đọc qua StateManager — không import uart_thread hay ai_engine trực tiếp.
- Không có time.sleep() — tất cả non-blocking.
- Validate đầu vào trước khi dispatch CMD.
"""
import time
import os
import logging
from flask import Blueprint, jsonify, request, current_app, render_template

logger = logging.getLogger(__name__)

api_bp = Blueprint("api", __name__, url_prefix="/api")

index_bp = Blueprint("index", __name__)

# Giá»›i háº¡n validation cho tá»«ng ACTION
ACTION_RULES = {
    "SET_FAN":    {"type": int,   "min": 0,    "max": 100},
    "SET_LED":    {"type": int,   "min": 0,    "max": 1},
    "SET_BUZZER": {"type": int,   "min": 0,    "max": 1},
    "SET_MIST":   {"type": int,   "min": 0,    "max": 1},
    "SET_TEMP":   {"type": float, "min": 10.0, "max": 60.0},
    "PING":       {"type": int,   "min": 0,    "max": 0},
}

_start_time = time.monotonic()


def _get_state():
    return current_app.config["STATE_MANAGER"]

def _get_dispatcher():
    return current_app.config["COMMAND_DISPATCHER"]

def _get_db():
    return current_app.config["DB_MANAGER"]

def _get_uart():
    return current_app.config["UART_THREAD"]


# -------------------------------------------------------------------- #

@api_bp.route("/data", methods=["GET"])
def get_data():
    state = _get_state()
    data = state.get_latest_data()

    if data is None:
        return jsonify({
            "error": "sensor_not_ready",
            "message": "Waiting for valid UART frame from ESP32"
        }), 503

    prediction = state.get_ai_prediction()
    actuators  = state.get_actuator_cache()

    return jsonify({
        "timestamp":   data.get("timestamp"),
        "system_mode": state.get_mode(),
        "sensor_data": {
            "temperature": data.get("temperature"),
            "humidity":    data.get("humidity"),
            "co2_ppm":     data.get("co2_ppm"),
            "light_raw":   data.get("light_raw"),
        },
        "current_actuators": {
            "fan_duty":      actuators.get("fan_duty"),
            "light_status":  actuators.get("light_status"),
            "buzzer_status": actuators.get("buzzer_status"),
            "mist_status":   actuators.get("mist_status"),
        },
        "ai_prediction": prediction,
    })


# -------------------------------------------------------------------- #

@api_bp.route("/alerts", methods=["GET"])
def get_alerts():
    """GET /api/alerts?limit=20 — trả về danh sách cảnh báo gần nhất."""
    try:
        limit = int(request.args.get("limit", 20))
    except ValueError:
        return jsonify({"error": "invalid_params", "message": "limit must be integer"}), 400
    rows = _get_db().query_alerts(limit=limit)
    return jsonify({"count": len(rows), "alerts": rows})


# -------------------------------------------------------------------- #

@api_bp.route("/history", methods=["GET"])
def get_history():
    try:
        minutes = int(request.args.get("minutes", 60))
        limit   = int(request.args.get("limit", 500))
    except ValueError:
        return jsonify({"error": "invalid_params",
                        "message": "minutes and limit must be integers"}), 400

    rows = _get_db().query_history(minutes=minutes, limit=limit)
    return jsonify({"count": len(rows), "data": rows})


# -------------------------------------------------------------------- #

@api_bp.route("/mode", methods=["POST"])
def set_mode():
    body = request.get_json(silent=True) or {}
    mode = body.get("mode", "")

    if mode not in ("AUTO", "MANUAL"):
        return jsonify({"error": "invalid_mode",
                        "message": "mode must be AUTO or MANUAL"}), 400

    _get_state().set_mode(mode)
    msg = "AI overrides enabled" if mode == "AUTO" else "AI overrides disabled"
    return jsonify({"status": "success", "current_mode": mode, "message": msg})


# -------------------------------------------------------------------- #

@api_bp.route("/command", methods=["POST"])
def send_command():
    state = _get_state()

    if state.get_mode() != "MANUAL":
        return jsonify({"error": "auto_mode_locked",
                        "message": "Switch to MANUAL mode to send commands"}), 403

    if not state.is_uart_connected():
        return jsonify({"error": "uart_disconnected",
                        "message": "ESP32 is not responding"}), 503

    body   = request.get_json(silent=True) or {}
    action = body.get("action", "")
    value  = body.get("value")

    if action not in ACTION_RULES:
        return jsonify({"error": "unknown_action",
                        "message": f"Valid actions: {list(ACTION_RULES.keys())}"}), 400

    rule = ACTION_RULES[action]
    try:
        typed_val = rule["type"](value)
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_value",
                        "message": f"value must be {rule['type'].__name__}"}), 400

    if not (rule["min"] <= typed_val <= rule["max"]):
        return jsonify({
            "error": "value_out_of_range",
            "message": f"{action} value must be {rule['type'].__name__} "
                       f"in [{rule['min']}, {rule['max']}]"
        }), 400

    str_val = f"{typed_val:.1f}" if rule["type"] is float else str(int(typed_val))

    # Dispatch qua CommandDispatcher â€” khÃ´ng gá»i serial trá»±c tiáº¿p
    _get_dispatcher().dispatch_manual(action, str_val)

    # Build frame string Ä‘á»ƒ tráº£ vá» trong response (info only)
    payload = f"CMD:{action}:{str_val}"
    xor_val = 0
    for c in payload:
        xor_val ^= ord(c)
    frame = f"{payload}*{xor_val:02X}\n"

    return jsonify({
        "status":     "sent",
        "uart_frame": frame,
        "note":       "ACK status tracked internally by uart_thread",
    })


# -------------------------------------------------------------------- #

@api_bp.route("/status", methods=["GET"])
def get_status():
    state = _get_state()
    db    = _get_db()

    secs_ago = state.seconds_since_last_rx()
    return jsonify({
        "uart_connected":              state.is_uart_connected(),
        "last_uart_rx_timestamp":      None if secs_ago == float("inf") else
                                       f"~{secs_ago:.1f}s ago",
        "last_uart_rx_seconds_ago":    round(secs_ago, 1) if secs_ago != float("inf") else None,
        "ai_sliding_window_ready":     state.is_window_ready(),
        "ai_sliding_window_size":      state.window_size(),
        "db_size_mb":                  round(db.get_db_size_mb(), 2),
        "uptime_seconds":              round(time.monotonic() - _start_time),
        "system_mode":                 state.get_mode(),
    })


# -------------------------------------------------------------------- #
# MOCK API CHO BÁO CÁO (DÙNG ĐỂ GIẢ LẬP NHIỆT ĐỘ / CO2)
# -------------------------------------------------------------------- #

@api_bp.route("/mock", methods=["POST"])
def mock_sensor_data():
    """Nhận JSON: {"temperature": 35.0, "co2_ppm": 2000} và tiêm vào hệ thống."""
    state = _get_state()
    body = request.get_json(silent=True) or {}
    
    # Lấy dữ liệu hiện tại làm nền, chỉ ghi đè các thông số được gửi lên
    current = state.get_latest_data()
    if not current:
        from datetime import datetime, timezone
        current = {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
            "temperature": 27.0,
            "humidity": 60.0,
            "co2_ppm": 400,
            "light_raw": 1000,
            "fan_duty": 0,
            "led_status": 0,
            "buzzer_status": 0,
            "mist_led_status": 0
        }
    
    if "temperature" in body:
        current["temperature"] = float(body["temperature"])
    if "co2_ppm" in body:
        current["co2_ppm"] = int(body["co2_ppm"])
    if "humidity" in body:
        current["humidity"] = float(body["humidity"])

    # Cập nhật time hiện tại
    from datetime import datetime, timezone
    current["timestamp"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")

    # Bơm vào StateManager (như thể nhận từ UART)
    state.update_sensor_data(current)
    
    return jsonify({"status": "mocked", "data": current})


@index_bp.route("/")
def index():
    return render_template("index.html")
