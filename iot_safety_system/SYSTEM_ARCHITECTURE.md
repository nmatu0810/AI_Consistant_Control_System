```markdown
# Kiến trúc Hệ thống - AI-Assisted Environmental Control System

## Sơ đồ khối tổng quan (Edge-to-Control Architecture)

```text
┌─────────────────────────────────────────────────────────────────┐
│                        CONTROL LAYER                            │
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  STM32F407 Discovery Node                                │   │
│  │                                                          │   │
│  │  [Cảm biến DHT22, LDR, MQ135]                            │   │
│  │        │ ADC/I2C/GPIO                                    │   │
│  │  ┌─────▼─────┐   ┌───────────┐   ┌───────────┐           │   │
│  │  │ SensorTask│   │ PIDTask   │   │DisplayTask│           │   │
│  │  └─────┬─────┘   └─────┬─────┘   └─────┬─────┘           │   │
│  │        │               │               │                 │   │
│  │  ┌─────▼───────────────▼───────────────▼─────┐           │   │
│  │  │          FreeRTOS Core & Queues           │           │   │
│  │  └─────┬───────────────┬───────────────┬─────┘           │   │
│  │        │               │               │                 │   │
│  │  ┌─────▼─────┐   ┌─────▼─────┐   ┌─────▼─────┐           │   │
│  │  │ LoggerTask│   │ CommTask  │   │ OLED      │           │   │
│  │  └─────┬─────┘   └─────▲─────┘   │ SSD1306   │           │   │
│  │        │               │         └───────────┘           │   │
│  │  ┌─────▼───────────────▼─────┐ ┌─────────────┐           │   │
│  │  │        UART (115200)      │ │ Relay/PWM   │──> Quạt/Đèn│   │
│  │  └───────────────────────────┘ └──────▲──────┘           │   │
│  └──────────────────┬───────▲────────────│──────────────────┘   │
│                     │       │            │ (Khẩn cấp/Từ Pi)     │
└─────────────────────┼───────┼────────────┼──────────────────────┘
   (Telemetry Data)   │       │ (Control   │
   `DATA:25.3:60:412` │       │ Commands)  │
┌─────────────────────▼───────┴────────────┼──────────────────────┐
│                     EDGE AI & DASHBOARD LAYER                   │
│                                                                 │
│  ┌───────────────────────────────────────┼──────────────────┐   │
│  │  Raspberry Pi 3B+                     │                  │   │
│  │  ┌────────────────────────────────────┼───────────────┐  │   │
│  │  │ gateway_main.py (Python Asyncio)   │               │  │   │
│  │  │ ┌──────────────┐   ┌───────────────┴───┐           │  │   │
│  │  │ │ UART Reader  │──>│ AI Model (TFLite) │──>(Lệnh)  │  │   │
│  │  │ │ (pyserial)   │   │ (Dự đoán xu hướng)│           │  │   │
│  │  │ └──────┬───────┘   └────────┬──────────┘           │  │   │
│  │  │        │                    │                      │  │   │
│  │  │ ┌──────▼────────────────────▼──────┐               │  │   │
│  │  │ │         Local SQLite DB          │               │  │   │
│  │  │ └──────┬───────────────────────────┘               │  │   │
│  │  └────────┼───────────────────────────────────────────┘  │   │
│  │           │                                              │   │
│  │  ┌────────▼───────────────────────────────────────────┐  │   │
│  │  │ Flask Web Dashboard                                │  │   │
│  │  │ - Cung cấp API nội bộ cho Frontend                 │  │   │
│  │  │ - Render HTML/CSS/JS (Bootstrap)                   │  │   │
│  │  │ - Chart.js (Vẽ biểu đồ phía Client)                │  │   │
│  │  └────────┬───────────────────────────────────────────┘  │   │
│  └───────────┼──────────────────────────────────────────────┘   │
└──────────────┼──────────────────────────────────────────────────┘
               │ HTTP (Port 5000)
┌──────────────▼──────────────────────────────────────────────────┐
│                   CLIENT LAYER (Trình duyệt Web)                │
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │ Trình duyệt Web (Laptop/Điện thoại)                      │   │
│  │ - Nhận dữ liệu từ Flask qua API                          │   │
│  │ - Tự dùng CPU để render biểu đồ Chart.js (Giảm tải Pi)   │   │
│  └──────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
```

## Luồng dữ liệu (Data Flow)

1. **Thu thập (STM32):** `SensorTask` đọc DHT22, MQ135.
2. **Truyền tải (STM32 -> Pi):** `LoggerTask` đóng gói dữ liệu thành chuỗi UART: `DATA:25.3:60:412\n` và gửi qua TX.
3. **Phân tích (Pi):** `gateway_main.py` đọc UART. Đẩy dữ liệu vào SQLite. Đồng thời, đưa dữ liệu vào mô hình AI `.tflite`.
4. **Phản hồi (Pi -> STM32):** Nếu AI dự đoán CO2 sắp vượt ngưỡng, Pi gửi lệnh UART: `CMD:FAN_ON:100\n` xuống STM32.
5. **Thực thi (STM32):** `CommTask` nhận lệnh, chuyển qua Queue cho `PIDTask` xuất xung PWM điều khiển quạt.
6. **Hiển thị (Trình duyệt):** Người dùng mở web, Flask query SQLite trả về JSON, Chart.js vẽ biểu đồ.

## Kiến trúc FreeRTOS (Control Node)

* **Bộ nhớ:** Giới hạn cấp phát tĩnh. Sử dụng Queue kích thước cố định để giao tiếp giữa các Task.
* **PID Loop:** `PIDTask` chạy ở chu kỳ cố định (ví dụ: 100ms) để đảm bảo thuật toán điều khiển mượt mà, độc lập với tốc độ đọc cảm biến.

## Ports & Services (Edge Node)

Hệ thống được thiết kế tinh gọn để chạy trên Pi 3B+ (1GB RAM), loại bỏ hoàn toàn các dịch vụ nặng.

| Service | Port | Chức năng |
| :--- | :--- | :--- |
| Flask Web App | 5000 | Phục vụ Dashboard HTML và API |
| SQLite | Local File | Lưu trữ lịch sử môi trường |
| UART Serial | /dev/ttyS0 | Giao tiếp Pi <-> STM32 |
```
