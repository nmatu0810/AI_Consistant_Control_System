# AI-Assisted Environmental Control System

Hệ thống điều khiển và giám sát môi trường vòng kín (Closed-loop) thời gian thực. STM32F407 thu thập dữ liệu và chạy PID điều khiển quạt. Raspberry Pi 3B+ chạy AI inference (TFLite) để dự đoán xu hướng và gửi lệnh ngược về STM32 qua UART.

## Kiến trúc tổng quan

```
[DHT22, LDR, CCS811]
        |
        v
+-----------------------------+          +------------------------------+
|  STM32F407 (Control Node)   |--UART--> |  Raspberry Pi 3B+ (Edge)     |
|-----------------------------|          |------------------------------|
| - FreeRTOS (5 Tasks)        | <-UART-- | - AI Inference (TFLite)      |
| - PID Loop (500ms)          |          | - Flask Dashboard (port 5000)|
| - PWM: Quạt (TIM3_CH1)      |          | - SQLite (WAL mode)          |
| - Relay: Đèn (PD0)          |          | - UART Thread (pyserial)     |
+-----------------------------+          +------------------------------+
        |
        v
[Quạt PWM, Đèn Relay, OLED SSD1306]
```

**Luồng dữ liệu:**

1. `SensorTask` đọc DHT22, CCS811, LDR → ghi vào `SensorState` (Mutex).
2. `LoggerTask` lấy dữ liệu → gửi frame UART: `DATA:25.3:60.1:412:2048:75:1*6B\n` → kick IWDG.
3. Pi nhận frame → `uart_thread` parse → đẩy vào `StateManager`.
4. `ai_engine` lấy 10 mẫu từ sliding window → TFLite inference → dự đoán CO2/Temp 10 phút tới.
5. Nếu AI phát hiện nguy cơ → `command_dispatcher` gửi `CMD:SET_FAN:100*XX\n` về STM32.
6. `CommTask` nhận CMD → kiểm tra checksum → cập nhật `SystemConfig` → gửi ACK → PIDTask thực thi.
7. Người dùng mở `http://<pi_ip>:5000` → Chart.js vẽ biểu đồ thời gian thực từ `/api/data`.

## Yêu cầu phần cứng

| Thiết bị | Ghi chú |
|----------|---------|
| STM32F407VGT6 Discovery | Firmware C + FreeRTOS |
| Raspberry Pi 3B+ | Python 3.9+, 1GB RAM |
| DHT22 | Nối PA4 — **không dùng PA0** (PA0 là USER button trên Discovery) |
| CCS811 | I2C1 — PB6/PB7 |
| LDR | ADC1 PA1 |
| OLED SSD1306 | I2C2 — PB10/PB11 |
| Quạt DC + driver | TIM3_CH1 PA6 (PWM) |
| Relay | PD0 |

## Khởi động nhanh

### 1. Nạp firmware STM32

```bash
cd src/sensor_node/
pio run --target upload --environment disco_f407vg
```

Hoặc dùng script tiện ích (yêu cầu OpenOCD + ST-Link):

```bash
./scripts/flash_stm32.sh
```

### 2. Khởi động Pi

```bash
cd src/edge_gateway/
pip install -r requirements.txt
python app_main.py
```

Hoặc dùng script tiện ích:

```bash
./scripts/start_pi.sh
```

Dashboard truy cập tại: `http://<pi_ip>:5000`

### 3. Test offline (không cần STM32)

```bash
# Giả lập STM32 gửi UART liên tục
python tools/uart_simulator/simulate_stm32.py

# Chạy trong terminal khác
python src/edge_gateway/app_main.py
```

## Cấu trúc thư mục

```
iot_safety_system/
├── docs/
│   ├── protocol/uart_protocol.md      # Định nghĩa frame UART + checksum
│   ├── api_specs/flask_api.md         # Flask REST API endpoints
│   └── freertos_task_design.md        # Chi tiết 5 task FreeRTOS
├── src/
│   ├── sensor_node/                   # Firmware STM32F407 (C + FreeRTOS)
│   └── edge_gateway/                  # Raspberry Pi (Python)
│       ├── app_main.py                # Entry point duy nhất
│       ├── core/                      # UART thread, AI engine, DB manager
│       └── web/                       # Flask routes, templates, static
├── tools/
│   ├── training/                      # Huấn luyện LSTM trên máy tính mạnh
│   └── uart_simulator/                # Giả lập STM32 để test Pi offline
└── tests/
    ├── test_sensor_node/              # Unity tests cho C (PID, checksum)
    ├── test_edge_gateway/             # Pytest: uart_thread với serial giả
    ├── test_ai_engine/                # Pytest: sliding window, inference
    └── test_dashboard/               # Pytest: Flask test client
```

## Tài liệu kỹ thuật

- [Kiến trúc hệ thống chi tiết](SYSTEM_ARCHITECTURE.md)
- [Giao thức UART](docs/protocol/uart_protocol.md)
- [Flask API](docs/api_specs/flask_api.md)
- [FreeRTOS Task Design](docs/freertos_task_design.md)
- [Luật lập trình & ràng buộc công nghệ](CLAUDE.md)
