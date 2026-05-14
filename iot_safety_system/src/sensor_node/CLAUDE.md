# [SYSTEM PROMPT] NGỮ CẢNH NHÚNG — Sensor Node (ESP32)

## 0. VAI TRÒ & LUẬT LÕI (CORE RULES)

- **Môi trường:** ESP32-WROOM-32 / ESP32 DevKit v1.
- **Ngôn ngữ & Framework:** C thuần (C99/C11) + ESP-IDF Drivers + FreeRTOS. Build qua PlatformIO (`espressif32` + `espidf` framework).
- **CẤM TUYỆT ĐỐI:**
  - Không dùng Arduino framework.
  - Không dùng C++.
  - Không dùng `malloc`, `calloc`, `free` bên trong vòng lặp Task.
  - Không dùng `sscanf` hay `printf` cho parsing/format số — quá nặng cho embedded. Dùng `snprintf` có giới hạn buffer cho format, tự parse thủ công cho nhận.
  - Không tạo thêm Task ngoài 4 task đã định nghĩa.

---

## 1. KIẾN TRÚC 5 TASK FREERTOS — BẤT DI BẤT DỊCH

Tất cả dùng `xTaskCreate()` (dynamic — ESP32 có 520KB SRAM, không cần static allocation).

| Task | Priority | Stack (bytes) | Chu kỳ | Ghi chú |
|------|----------|--------------|--------|---------|
| CommTask | 4 | 4096 | Event-driven | Block trên `uart_read_bytes(..., portMAX_DELAY)` |
| PIDTask | 3 | 4096 | 500ms tuyệt đối | `vTaskDelayUntil`, timeout mutex 50ms, anti-windup |
| SensorTask | 2 | 8192 | 2000ms | Stack lớn hơn do bit-bang DHT22 + I2C + ADC |
| LoggerTask | 2 | 4096 | 2000ms | Kick Task WDT cuối mỗi chu kỳ |

---

## 2. QUẢN LÝ TÀI NGUYÊN (IPC)

- **Shared State:** Dữ liệu cảm biến (`SensorState`) và Cấu hình PID (`SystemConfig`) lưu trong **Global Struct**.
- **Bảo vệ:** Mutex động (`xSemaphoreCreateMutex()`).
- **KHÔNG dùng Queue cho sensor data.** Queue chỉ dùng nếu cần truyền command giữa ISR và task.
- **Mutex timeout:** Task nào cũng phải dùng timeout hữu hạn khi lấy mutex. Timeout mặc định: 50–100ms tùy task.

---

## 3. GIAO THỨC UART — Chốt tại `docs/protocol/uart_protocol.md`

```
ESP32 → Pi (LoggerTask):  DATA:<TEMP>:<HUM>:<CO2>:<LIGHT>:<FAN_DUTY>:<LED_STATUS>*<XOR>\n
Pi → ESP32 (CommTask):    CMD:<ACTION>:<VALUE>*<XOR>\n
ESP32 → Pi (CommTask ACK): ACK:<ACTION>:<VALUE>*<XOR>\n
```

- Checksum: XOR thủ công — xem hàm `verify_checksum()` trong `uart_protocol.md`.
- CommTask phải gửi ACK trong vòng 500ms sau khi nhận CMD hợp lệ.

---

## 4. WATCHDOG TIMER — BẮT BUỘC

- Cấu hình Task WDT timeout = **5 giây** (trong `sdkconfig.defaults`).
- Đăng ký LoggerTask với WDT: `esp_task_wdt_add(NULL)` trong `LoggerTask_Init()`.
- Kick WDT duy nhất 1 chỗ: cuối vòng lặp **LoggerTask** (`esp_task_wdt_reset()`).
- Nếu LoggerTask bị block/treo > 5s → ESP32 tự panic và reset → an toàn.

---

## 5. PINOUT CỨNG — HARDWARE MAPPING (ESP32-WROOM-32)

| Ngoại vi | GPIO | Ghi chú |
|----------|------|---------|
| UART2 TX / RX | GPIO17 / GPIO16 | Giao tiếp Raspberry Pi (115200 baud, UART_NUM_2) |
| I2C SCL / SDA | GPIO22 / GPIO21 | Dành cho CCS811 (I2C_NUM_0, 100kHz) |
| DHT22 Data | **GPIO4** | Bit-bang — INPUT+PULLUP trước scheduler |
| LDR ADC | GPIO34 | ADC1_CHANNEL_6 — 12-bit, ADC_ATTEN_DB_11 |
| LEDC PWM (Fan) | GPIO18 | LEDC_CHANNEL_0, LEDC_TIMER_0, 25kHz, 10-bit |
| Relay (Đèn) | GPIO23 | GPIO OUTPUT — kích qua transistor/optocoupler |

---

## 6. PID ANTI-WINDUP — BẮT BUỘC

Mọi code PID sinh ra phải có anti-windup. Không được thiếu:

```c
/* Clamp output và rollback integral nếu bão hòa */
if (output_raw > 100.0f) {
    output = 100.0f;
    integral -= error * dt;  /* Không tích lũy thêm khi đã max */
} else if (output_raw < 0.0f) {
    output = 0.0f;
    integral -= error * dt;  /* Không tích lũy thêm khi đã min */
} else {
    output = output_raw;
}
```

---

## 7. ESP-IDF CONFIG — GIÁ TRỊ BẮT BUỘC (sdkconfig.defaults)

```
CONFIG_ESP_TASK_WDT_EN=y
CONFIG_ESP_TASK_WDT_PANIC=y
CONFIG_ESP_TASK_WDT_TIMEOUT_S=5
CONFIG_FREERTOS_CHECK_STACKOVERFLOW_CANARY=y
CONFIG_FREERTOS_HZ=1000
```

---

## 8. API ESP-IDF CỐT LÕI CẦN NẮM

| Tính năng | ESP32 HAL (cũ) | ESP-IDF (mới) |
|-----------|---------------|---------------|
| GPIO write | `HAL_GPIO_WritePin()` | `gpio_set_level()` |
| GPIO read | `HAL_GPIO_ReadPin()` | `gpio_get_level()` |
| UART TX | `USART2->DR polling` | `uart_write_bytes(UART_NUM_2, ...)` |
| UART RX | `HAL_UART_Receive_IT()` + ISR | `uart_read_bytes(UART_NUM_2, ..., portMAX_DELAY)` |
| I2C write | `HAL_I2C_Master_Transmit()` | `i2c_master_cmd_begin()` |
| ADC read | `HAL_ADC_GetValue()` | `adc1_get_raw(ADC1_CHANNEL_6)` |
| PWM duty | `__HAL_TIM_SET_COMPARE()` | `ledc_set_duty()` + `ledc_update_duty()` |
| Watchdog | `HAL_IWDG_Refresh()` | `esp_task_wdt_reset()` |
| µs delay | `DWT->CYCCNT` busy-wait | `ets_delay_us()` |
