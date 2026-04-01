# [SYSTEM PROMPT] NGỮ CẢNH NHÚNG — Sensor Node (STM32F407)

## 0. VAI TRÒ & LUẬT LÕI (CORE RULES)

- **Môi trường:** STM32F407VGT6 — Discovery Board.
- **Ngôn ngữ & Framework:** C thuần (C99/C11) + STM32 HAL Drivers + FreeRTOS. Build qua PlatformIO (`stm32cube`).
- **CẤM TUYỆT ĐỐI:**
  - Không dùng Arduino framework.
  - Không dùng C++.
  - Không dùng `malloc`, `calloc`, `free` ở bất kỳ đâu.
  - Không dùng `sscanf` hay `printf` cho parsing/format số — quá nặng cho embedded. Dùng `snprintf` có giới hạn buffer cho format, tự parse thủ công cho nhận.
  - Không tạo thêm Task ngoài 5 task đã định nghĩa.

---

## 1. KIẾN TRÚC 5 TASK FREERTOS — BẤT DI BẤT DỊCH

Tất cả phải dùng `xTaskCreateStatic`. Bộ nhớ stack và TCB khai báo `static`.

| Task | Priority | Stack | Chu kỳ | Ghi chú |
|------|----------|-------|--------|---------|
| CommTask | 4 | 256W | Event-driven | Đánh thức bằng `vTaskNotifyGiveFromISR` từ ISR UART |
| PIDTask | 3 | 256W | 500ms tuyệt đối | `vTaskDelayUntil`, timeout mutex 50ms, anti-windup |
| SensorTask | 2 | 512W | 1000ms | Stack lớn hơn do bit-bang DHT22 + I2C HAL |
| LoggerTask | 2 | 256W | 2000ms | Kick IWDG cuối mỗi chu kỳ |
| DisplayTask | 1 | 256W | 2000ms | Priority thấp nhất — không ảnh hưởng safety |

---

## 2. QUẢN LÝ TÀI NGUYÊN (IPC)

- **Shared State:** Dữ liệu cảm biến (`SensorState`) và Cấu hình PID (`SystemConfig`) lưu trong **Global Struct**.
- **Bảo vệ:** Mutex tĩnh (`xSemaphoreCreateMutexStatic`).
- **KHÔNG dùng Queue cho sensor data.** Queue chỉ dùng nếu cần truyền command giữa ISR và task.
- **Mutex timeout:** Task nào cũng phải dùng timeout hữu hạn khi lấy mutex, **NGOẠI TRỪ** CommTask đang chờ notify (không giữ mutex khi chờ). Timeout mặc định: 50–100ms tùy task.

---

## 3. GIAO THỨC UART — Chốt tại `docs/protocol/uart_protocol.md`

```
STM32 → Pi (LoggerTask):  DATA:<TEMP>:<HUM>:<CO2>:<LIGHT>:<FAN_DUTY>:<LED_STATUS>*<XOR>\n
Pi → STM32 (CommTask):    CMD:<ACTION>:<VALUE>*<XOR>\n
STM32 → Pi (CommTask ACK): ACK:<ACTION>:<VALUE>*<XOR>\n
```

- Checksum: XOR thủ công — xem hàm `verify_checksum()` trong `uart_protocol.md`.
- CommTask phải gửi ACK trong vòng 500ms sau khi nhận CMD hợp lệ.

---

## 4. WATCHDOG TIMER (IWDG) — BẮT BUỘC

- Cấu hình IWDG timeout = **5 giây**.
- Kick IWDG duy nhất 1 chỗ: cuối vòng lặp **LoggerTask** (`HAL_IWDG_Refresh(&hiwdg)`).
- Nếu LoggerTask bị block/treo > 5s → MCU tự reset → an toàn.

---

## 5. PINOUT CỨNG — HARDWARE MAPPING

> **Lưu ý PA0:** PA0 là nút USER trên Discovery board. **DHT22 phải dùng PA4**, không được dùng PA0.

| Ngoại vi | Pin | Ghi chú |
|----------|-----|---------|
| USART2 TX / RX | PA2 / PA3 | Giao tiếp Raspberry Pi (115200 baud) |
| I2C1 SCL / SDA | PB6 / PB7 | Dành riêng cho CCS811 |
| I2C2 SCL / SDA | PB10 / PB11 | Dành riêng cho OLED SSD1306 |
| DHT22 Data | **PA4** | Bit-bang GPIO — **KHÔNG dùng PA0** |
| LDR ADC | PA1 | ADC1 Channel 1 — giá trị thô 0–4095 |
| TIM3_CH1 PWM | PA6 | Băm xung điều khiển quạt (0–100%) |
| Relay (Đèn) | PD0 | GPIO Output — kích qua transistor/optocoupler |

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

## 7. FREERTOS CONFIG — GIÁ TRỊ BẮT BUỘC

```c
configSUPPORT_STATIC_ALLOCATION  = 1
configSUPPORT_DYNAMIC_ALLOCATION = 0   /* Cấm heap động */
configCHECK_FOR_STACK_OVERFLOW   = 2   /* Phát hiện stack overflow */
configUSE_TASK_NOTIFICATIONS     = 1   /* Cho vTaskNotifyGiveFromISR */
```
