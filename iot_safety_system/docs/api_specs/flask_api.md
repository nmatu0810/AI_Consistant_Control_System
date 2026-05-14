# Flask REST API Specification — Edge Gateway (Raspberry Pi 3B+)

Base URL: `http://<pi_ip>:5000`
Content-Type mặc định: `application/json`

> **CORS:** API bật `flask-cors` cho tất cả route `/api/*` để trình duyệt trên máy khác mạng LAN có thể gọi được. Nếu không có CORS, `dashboard.js` fetch sẽ bị block bởi Same-Origin Policy.

---

## 1. Dữ liệu Thời gian thực

### GET /api/data

Trả về snapshot mới nhất từ RAM (`StateManager.latest_data`). **Không chọc vào SQLite.**

**Response 200:**
```json
{
  "timestamp": "2026-03-25T10:30:00",
  "system_mode": "AUTO",
  "sensor_data": {
    "temperature": 25.3,
    "humidity": 60.1,
    "co2_ppm": 412,
    "light_raw": 2048
  },
  "current_actuators": {
    "fan_duty": 75,
    "light_status": "OFF"
  },
  "ai_prediction": {
    "predicted_co2_10m": 480,
    "predicted_temp_10m": 26.1,
    "suggested_action": "SET_FAN"
  }
}
```

**Response 503 — UART chưa sẵn sàng:**
```json
{ "error": "sensor_not_ready", "message": "Waiting for valid UART frame from ESP32" }
```

---

## 2. Lịch sử

### GET /api/history

Đọc từ SQLite (WAL mode — không block luồng ghi ngầm).

**Query Parameters:**

| Param | Kiểu | Default | Max | Chức năng |
|-------|------|---------|-----|-----------|
| `minutes` | int | 60 | 1440 | Lấy dữ liệu trong X phút gần nhất |
| `limit` | int | 500 | 2000 | Giới hạn số records (tránh tràn RAM client) |

**Response 200:**
```json
{
  "count": 120,
  "data": [
    { "ts": "2026-03-25T09:30:00", "temperature": 24.8, "humidity": 61.0, "co2_ppm": 405, "light_raw": 1900 },
    { "ts": "2026-03-25T09:30:02", "temperature": 24.9, "humidity": 61.2, "co2_ppm": 408, "light_raw": 1950 }
  ]
}
```

---

## 3. Điều khiển & Cấu hình

### POST /api/mode

Chuyển đổi giữa AUTO (AI nắm quyền) và MANUAL (user điều khiển). Tránh race condition giữa AI override và lệnh từ người dùng.

**Request Body:**
```json
{ "mode": "MANUAL" }
```
Giá trị hợp lệ: `"AUTO"` hoặc `"MANUAL"`. Các giá trị khác trả về 400.

**Response 200:**
```json
{ "status": "success", "current_mode": "MANUAL", "message": "AI overrides disabled" }
```

**Response 400 — Giá trị mode không hợp lệ:**
```json
{ "error": "invalid_mode", "message": "mode must be AUTO or MANUAL" }
```

---

### POST /api/command

Gửi lệnh điều khiển xuống ESP32 qua UART. **Chỉ hoạt động ở chế độ MANUAL.**

**Request Body:**
```json
{ "action": "SET_FAN", "value": 80 }
```

**Input Validation — Bắt buộc kiểm tra trước khi gửi UART:**

| ACTION | Kiểu `value` | Ràng buộc | Lỗi nếu vi phạm |
|--------|-------------|-----------|-----------------|
| `SET_FAN` | int | 0 ≤ value ≤ 100 | 400 `value_out_of_range` |
| `SET_LED` | int | value = 0 hoặc 1 | 400 `value_out_of_range` |
| `SET_TEMP` | float | 10.0 ≤ value ≤ 60.0 | 400 `value_out_of_range` |
| `PING` | int | value = 0 | 400 `value_out_of_range` |
| *(khác)* | — | — | 400 `unknown_action` |

**Response 200 — Lệnh đã gửi và nhận ACK:**
```json
{ "status": "sent", "uart_frame": "CMD:SET_FAN:80*5B\n", "ack_received": true }
```

**Response 200 — Gửi nhưng không nhận được ACK (sau 2 lần retry):**
```json
{ "status": "sent_no_ack", "uart_frame": "CMD:SET_FAN:80*5B\n", "ack_received": false }
```

**Response 400 — Validation lỗi:**
```json
{ "error": "value_out_of_range", "message": "SET_FAN value must be integer 0-100" }
```

**Response 403 — Đang ở chế độ AUTO:**
```json
{ "error": "auto_mode_locked", "message": "Switch to MANUAL mode to send commands" }
```

**Response 503 — UART không kết nối:**
```json
{ "error": "uart_disconnected", "message": "ESP32 is not responding" }
```

---

## 4. Trạng thái Hệ thống

### GET /api/status

Giám sát sức khỏe Pi và kết nối ESP32.

**Response 200:**
```json
{
  "uart_connected": true,
  "last_uart_rx_timestamp": "2026-03-25T10:29:58",
  "last_uart_rx_seconds_ago": 1.8,
  "ai_sliding_window_ready": true,
  "ai_sliding_window_size": 10,
  "db_size_mb": 1.4,
  "uptime_seconds": 3600,
  "system_mode": "AUTO"
}
```

---

## 5. Ghi chú Triển khai

### CORS

```python
# Bắt buộc thêm vào app_main.py
from flask_cors import CORS
CORS(app, resources={r"/api/*": {"origins": "*"}})
```

### Thread Safety trong Routes

`web/routes.py` chỉ được đọc dữ liệu qua `StateManager` với Lock đã bọc sẵn. Tuyệt đối không trực tiếp import `uart_thread` hay `ai_engine`.

```python
# Đúng
data = state_manager.get_latest_data()  # Lock nằm trong hàm này

# Sai — race condition
data = global_latest_data  # Không có Lock
```

### Không dùng `time.sleep()` trong Route Handler

Mọi route phải non-blocking. Nếu cần chờ ACK, logic chờ ACK nằm trong `command_dispatcher.py`, không nằm trong route.
