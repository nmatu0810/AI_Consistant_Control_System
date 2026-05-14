# SESSION LOG — IoT Safety System

> File này được AI tự động cập nhật ở đầu mỗi session mới.
> Mục đích: bàn giao ngữ cảnh giữa các session & kiểm soát chi phí token.

---

## Session #1 — 2026-04-21

### Người dùng
- Email: tuanthd9a@gmail.com
- Board: ESP32 DevKit V1 (30-pin)

### Mục tiêu session
Migrate toàn bộ codebase từ ESP32 (HAL) sang ESP32 (ESP-IDF), không dùng Arduino framework.

---

### Files đã TẠO MỚI (`??` trong git status)

| File | Nội dung |
|------|----------|
| `src/sensor_node/sdkconfig.defaults` | Cấu hình ESP-IDF: Task WDT 5s, FreeRTOS HZ=1000, stack canary |
| `src/sensor_node/sdkconfig.esp32dev` | sdkconfig build cho board esp32dev |
| `src/sensor_node/CMakeLists.txt` | CMake top-level cho ESP-IDF build |
| `src/sensor_node/src/CMakeLists.txt` | CMake source list cho ESP-IDF |
| `src/edge_gateway/core/__init__.py` | Init package edge gateway core |
| `src/edge_gateway/web/__init__.py` | Init package edge gateway web |

---

### Files đã SỬA (`M` trong git status)

| File | Thay đổi chính |
|------|---------------|
| `src/sensor_node/platformio.ini` | `esp32` → `espressif32`, framework `espidf`, board `esp32dev`, thêm env test_ccs811/test_dht22 |
| `src/sensor_node/src/main.c` | Viết lại hoàn toàn: `app_main()`, 4 task FreeRTOS, relay GPIO23 (bỏ GPIO5 do boot strapping), DHT22 pullup |
| `src/sensor_node/src/sensor_task.c` | Viết lại: DHT22 bit-bang dùng `ets_delay_us()`+`esp_timer_get_time()`, CCS811 I2C ESP-IDF legacy driver, LDR ADC1 `ADC_ATTEN_DB_12`, thêm **8-sample averaging cho LDR** |
| `src/sensor_node/src/sensor_task.h` | Cập nhật prototype |
| `src/sensor_node/src/comm_task.c` | ISR ring buffer → `uart_driver_install()` + `uart_read_bytes(portMAX_DELAY)`, relay dùng GPIO23 |
| `src/sensor_node/src/comm_task.h` | Xoá khai báo `CommTask_ISR_PushByte()` |
| `src/sensor_node/src/pid_task.c` | TIM3 HAL → LEDC ESP-IDF (25kHz, 10-bit, GPIO18), **fix bug PID direction** (`setpoint-temp` → `temp-setpoint` cho cooling), anti-windup giữ nguyên |
| `src/sensor_node/src/pid_task.h` | Cập nhật |
| `src/sensor_node/src/display_task.c` | **Xoá toàn bộ OLED** — chỉ còn skeleton `vTaskDelete(NULL)` |
| `src/sensor_node/src/display_task.h` | Xoá khai báo OLED |
| `src/sensor_node/src/logger_task.c` | IWDG HAL → `esp_task_wdt_add(NULL)` + `esp_task_wdt_reset()` |
| `src/sensor_node/src/logger_task.h` | Cập nhật |
| `src/sensor_node/src/uart_protocol.c` | `USART2->DR` polling → `uart_write_bytes(UART_NUM_2, ...)` |
| `src/sensor_node/src/shared_types.h` | `PWM_MAX_CCR=3359` (TIM3) → `PWM_MAX_DUTY=1023` (LEDC 10-bit) |
| `src/sensor_node/src/FreeRTOSConfig.h` | Đơn giản hoá: bỏ hết config ARM Cortex-M, chỉ giữ `INCLUDE_*` macros (ESP-IDF tự quản lý FreeRTOS config) |
| `src/sensor_node/freertos_middleware.py` | Đánh dấu obsolete (ESP-IDF tích hợp FreeRTOS native) |
| `scripts/flash_esp32.sh` | Nội dung → flash ESP32 bằng `pio run --target upload --environment esp32dev` |
| `tools/uart_simulator/simulate_esp32.py` | Docstring/argparse cập nhật thành "ESP32 UART Simulator" |
| `CLAUDE.md` (iot_safety_system) | ESP32→ESP32, 5 task→4 task, HAL→ESP-IDF API, thêm rule auto-update SESSION_LOG |
| `src/sensor_node/CLAUDE.md` | Viết lại hoàn toàn: pinout table ESP32, 4-task architecture, bảng so sánh ESP32 HAL vs ESP-IDF API |
| `docs/freertos_task_design.md` | Cập nhật tất cả ESP32/HAL references, stack size theo bytes, WDT section |

---

### Files đã XOÁ (`D` trong git status)

| File | Lý do |
|------|-------|
| `src/sensor_node/src/FreeRTOSConfig.h` | ESP-IDF quản lý FreeRTOS qua `sdkconfig`, file này không cần và gây conflict. Backup tại `FreeRTOSConfig.h.bak` |

---

### Bug đã FIX

| # | Vấn đề | Nguyên nhân | Fix |
|---|--------|-------------|-----|
| 1 | **GPIO5 relay kích lúc boot** | GPIO5 có internal pull-up HIGH khi ESP32 boot | Đổi sang GPIO23 (không có pull-up đặc biệt) |
| 2 | **Fan không chạy dù T > setpoint** | `error = setpoint - temp` → âm khi nóng → output = 0 | Đổi thành `error = temp - setpoint` (cooling logic) |
| 3 | **LDR values nhảy loạn (0→4095)** | ADC ESP32 noise cao + có thể module LDR cấp 5V làm A0 vượt 3.9V | Thêm 8-sample average trong `ldr_read_raw()` |
| 4 | **DHT22 decode sai lần đầu** | Bug decode 16-bit trong bản build cũ (log cũ) | Đã fix trong code ESP-IDF hiện tại |

---

### Phân tích log thực tế (`ketqua.md`)

Log từ ESP32 thực tế sau khi flash:
- **DHT22**: ✅ Ổn định — T=32.3°C, H=71.0%
- **CCS811**: ✅ Warm-up bình thường — CO2 từ 1698 → 4095 ppm (warming up ~10 phút đầu)
- **LDR**: ❌ Erratic — 0, 2726, 4095, 603... (đã fix bằng averaging + khuyến nghị dùng 3.3V cho module)
- **Fan duty**: ❌ = 0 dù T > setpoint — đã fix bug PID direction

---

### Khuyến nghị phần cứng còn lại

- **LDR module 4 chân**: Kết nối VCC → **3.3V** (không phải 5V), GND, A0 → GPIO34. D0 không cần nối.
  Lý do: Nếu dùng 5V, ngõ ra A0 có thể vượt 3.9V, gây ADC saturate ở 4095.

---

### Ước tính token tiêu thụ

> ⚠️ Claude Code không truy cập được số liệu token thực tế từ API.
> Để xem chính xác: truy cập [console.anthropic.com](https://console.anthropic.com) → Usage.

| Hạng mục | Ước tính |
|----------|----------|
| Input tokens (file reads + context) | ~180,000 – 250,000 tokens |
| Output tokens (code generated) | ~40,000 – 60,000 tokens |
| Context compression xảy ra | **Có** — session đã đạt giới hạn context, được tóm tắt tự động |
| Model sử dụng | `claude-sonnet-4-6` |
| Tổng ước tính (input+output) | **~220,000 – 310,000 tokens** |

---

### Trạng thái cuối session

| Hạng mục | Trạng thái |
|----------|------------|
| Migration ESP32 → ESP32 | ✅ Hoàn thành |
| Firmware có thể build với PlatformIO | ✅ (cần `pio run` lần đầu để gen includePath) |
| OLED removed | ✅ |
| PID direction fix | ✅ |
| LDR averaging | ✅ |
| Flash & test thực tế lần nữa | ✅ User đã flash ESP32 thành công |
| LDR phần cứng (nguồn 3.3V) | ✅ User đã sửa — kết nối VCC module LDR vào 3.3V |
| Nhúng TFLite model vào Raspberry Pi | ✅ Fix pipeline inference + tạo install_pi.sh |

---

*Được tạo tự động bởi Claude Sonnet 4.6 — 2026-04-21*
