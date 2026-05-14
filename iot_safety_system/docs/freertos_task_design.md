# FreeRTOS Task Design — ESP32 (ESP-IDF)

## 1. Sơ đồ Kiến trúc Đa nhiệm & Luồng Dữ liệu

Mô hình **Shared State + Mutex**. Dữ liệu cảm biến và cấu hình PID được lưu trong Global Struct, bảo vệ bằng Mutex riêng biệt. Không dùng Queue cho sensor data (1 writer, nhiều reader → Mutex phù hợp hơn).

```
┌──────────────────────────────────────────────────────────────────────┐
│                         FreeRTOS Scheduler                           │
│                                                                      │
│  ┌─────────────────┐      ┌──────────────────────┐                   │
│  │   CommTask      │      │   Global Struct       │                  │
│  │   Priority: 4   │      │   [SensorState]       │                  │
│  │   Stack: 256W   │      │   Protected by:       │                  │
│  │   Event-driven  │      │   xSensorMutex        │                  │
│  │  (TaskNotify)   │      └──────────▲────────────┘                  │
│  └──────┬──────────┘                 │ Write                         │
│         │ Write                      │                               │
│         ▼                     ┌──────┴──────────┐                    │
│  ┌──────────────────┐         │   SensorTask    │                    │
│  │  Global Struct   │         │   Priority: 2   │                    │
│  │  [SystemConfig]  │         │   Stack: 512W   │                    │
│  │  Protected by:   │         │   Cycle: 1000ms │                    │
│  │  xConfigMutex    │         └─────────────────┘                    │
│  └──────▲───────────┘                                                │
│         │                                                            │
│  ┌──────┴──────┐   ┌─────────────────┐   ┌───────────────────┐      │
│  │ DisplayTask │   │    PIDTask      │   │   LoggerTask      │      │
│  │ Priority: 1 │   │  Priority: 3   │   │   Priority: 2     │      │
│  │ Stack: 256W │   │  Stack: 256W    │   │   Stack: 256W     │      │
│  │ Cycle: 2s   │   │  Cycle: 500ms  │   │   Cycle: 2000ms   │      │
│  │ (I2C2-OLED) │   │  (vTaskDelay   │   │   (UART_TX +      │      │
│  └─────────────┘   │   Until)       │   │    IWDG Kick)     │      │
│                    └─────────────────┘   └───────────────────┘      │
└──────────────────────────────────────────────────────────────────────┘
```

---

## 2. Quản lý Tài nguyên Dùng chung (Shared Resources)

| Resource | Cơ chế bảo vệ | Ai ghi | Ai đọc |
|----------|--------------|--------|--------|
| `SensorState` (struct) | `xSensorMutex` | SensorTask | PIDTask, LoggerTask, DisplayTask |
| `SystemConfig` (struct) | `xConfigMutex` | CommTask | PIDTask |
| `UART2_TX` (UART_NUM_2 TX) | `xUartTxMutex` | LoggerTask, CommTask (ACK) | — |
| Bus I2C0 (GPIO22/21) | Tách vật lý | SensorTask (CCS811) | — |
| Bus SPI2 (GPIO14/13) | Tách vật lý | DisplayTask (OLED SSD1306) | — |

> **Thiết kế bus:** CCS811 dùng I2C0, OLED SSD1306 dùng SPI2 — không tranh chấp, không cần mutex cho bus.

---

## 3. Chi tiết 5 Task Cốt lõi

### 3.1. SensorTask — Priority 2

- **Chu kỳ:** 2000ms (`vTaskDelay(pdMS_TO_TICKS(2000))`)
- **Ngoại vi:** DHT22 (bit-bang GPIO4), CCS811 (I2C0 — GPIO22/GPIO21), LDR (ADC1_CH6 — GPIO34)
- **Giới hạn timeout I2C:** Mỗi lần gọi `i2c_master_cmd_begin()` phải dùng timeout tối đa 50ms. Nếu timeout → giữ giá trị cũ, không treo task.

**Luồng:**
```
Đọc DHT22 / CCS811 / LDR
→ xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(100))
→ Ghi SensorState
→ xSemaphoreGive(xSensorMutex)
→ vTaskDelay(1000ms)
```

---

### 3.2. CommTask — Priority 4 (Cao nhất)

- **Kiểu:** Event-driven — block trên `uart_read_bytes()`, **KHÔNG** dùng vTaskDelay.
- **Cơ chế:** ESP-IDF UART driver dùng ISR nội bộ để đẩy byte vào RX buffer. CommTask block trên `uart_read_bytes(UART_NUM_2, &byte, 1, portMAX_DELAY)` cho đến khi có byte.
- **Stack:** 4096 bytes. Không dùng `sscanf` trong task này — tự parse thủ công.

**Luồng:**
```
uart_read_bytes(..., portMAX_DELAY)  ← Block trên UART RX buffer
→ Build frame byte-by-byte cho đến khi gặp '\n'
→ verify_checksum()  → fail: drop, tiếp tục
→ Parse ACTION và VALUE
→ xSemaphoreTake(xConfigMutex, pdMS_TO_TICKS(50))
→ Cập nhật SystemConfig
→ xSemaphoreGive(xConfigMutex)
→ Gửi ACK frame qua UART (xUartTxMutex)
```

---

### 3.3. PIDTask — Priority 3

- **Chu kỳ tuyệt đối:** 500ms dùng `vTaskDelayUntil(&xLastWakeTime, pdMS_TO_TICKS(500))`.
- **Mutex timeout:** `pdMS_TO_TICKS(50)` — KHÔNG dùng `portMAX_DELAY`. Nếu không lấy được mutex trong 50ms → dùng giá trị cached từ chu kỳ trước, không bỏ qua PID iteration.
- **Anti-windup bắt buộc:** Clamp output `[0, 100]`. Chỉ tích lũy integral khi output chưa bão hòa.

**Công thức PID với Anti-windup:**
```c
error = setpoint - current_temp;
integral += error * dt;                       // Tích lũy trước

output_raw = Kp*error + Ki*integral + Kd*(error - prev_error)/dt;

// Anti-windup: clamp output và dừng tích lũy integral nếu bão hòa
if (output_raw > 100.0f) {
    output = 100.0f;
    integral -= error * dt;  // Rollback — không tích lũy khi đã max
} else if (output_raw < 0.0f) {
    output = 0.0f;
    integral -= error * dt;  // Rollback — không tích lũy khi đã min
} else {
    output = output_raw;
}

prev_error = error;
ledc_set_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0, (uint32_t)(output * 1024 / 100));
ledc_update_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0);
```

**Luồng:**
```
vTaskDelayUntil(&xLastWakeTime, 500ms)
→ xSemaphoreTake(xSensorMutex, 50ms)  → fail: dùng cached temp
→ Đọc SensorState.temperature → xSemaphoreGive
→ xSemaphoreTake(xConfigMutex, 50ms)  → fail: dùng cached setpoint
→ Đọc SystemConfig.setpoint → xSemaphoreGive
→ Tính PID + Anti-windup
→ Ghi TIM3_CCR1
```

---

### 3.4. LoggerTask — Priority 2

- **Chu kỳ:** 2000ms.
- **Nhiệm vụ thêm:** Kick IWDG mỗi chu kỳ. Nếu LoggerTask bị treo → watchdog reset toàn bộ MCU về trạng thái an toàn.

**Luồng:**
```
vTaskDelay(pdMS_TO_TICKS(2000))
→ xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(100))
→ Copy SensorState ra local struct
→ xSemaphoreGive(xSensorMutex)
→ snprintf() frame: DATA:<T>:<H>:<CO2>:<L>:<FAN>:<LED>*<XOR>\n
→ xSemaphoreTake(xUartTxMutex, pdMS_TO_TICKS(200))
→ uart_write_bytes(UART_NUM_2, ...)
→ xSemaphoreGive(xUartTxMutex)
→ esp_task_wdt_reset()   ← Task WDT kick ở đây
```

---

### 3.5. DisplayTask — Priority 1 (Thấp nhất)

- **Chu kỳ:** 2000ms.
- **Ngoại vi:** SSD1306 qua SPI2 (GPIO14/GPIO13) — tách hoàn toàn khỏi I2C0 của cảm biến.
- **Lý do priority thấp:** Delay màn hình 2-4 giây không ảnh hưởng an toàn hệ thống.

**Luồng:**
```
vTaskDelay(pdMS_TO_TICKS(2000))
→ xSemaphoreTake(xSensorMutex, pdMS_TO_TICKS(100))
→ Copy SensorState ra local
→ xSemaphoreGive(xSensorMutex)
→ SSD1306_Clear()
→ SSD1306_Printf(line1: "T:%.1f H:%.1f", ...)
→ SSD1306_Printf(line2: "CO2:%d FAN:%d%%", ...)
→ SSD1306_Update()  (I2C2_Transmit)
```

---

## 4. Watchdog Timer (IWDG) — Bắt buộc

| Tham số | Giá trị |
|---------|---------|
| Cơ chế | ESP-IDF Task Watchdog Timer (`esp_task_wdt`) |
| Timeout | **5 giây** (cấu hình qua `sdkconfig.defaults`) |
| Đăng ký task | `esp_task_wdt_add(NULL)` trong `LoggerTask_Init()` |
| Nơi kick | `LoggerTask`, cuối mỗi chu kỳ 2s (`esp_task_wdt_reset()`) |
| Kết quả khi timeout | `trigger_panic=true` → ESP32 panic dump → chip reset → FreeRTOS khởi động lại → Relay và LEDC về trạng thái an toàn |

> **Lý do chọn LoggerTask để kick:** LoggerTask là task cuối cùng trong chuỗi đọc cảm biến → xử lý → gửi. Nếu bất kỳ bước nào trên chuỗi bị treo, LoggerTask không thể hoàn thành → watchdog hết hạn → reset an toàn.

---

## 5. Cấu hình FreeRTOS bắt buộc (`sdkconfig.defaults`)

ESP-IDF quản lý FreeRTOS config qua `sdkconfig.defaults` — không cần `FreeRTOSConfig.h` tùy chỉnh:

```
CONFIG_FREERTOS_HZ=1000
CONFIG_FREERTOS_CHECK_STACKOVERFLOW_CANARY=y
CONFIG_ESP_TASK_WDT_EN=y
CONFIG_ESP_TASK_WDT_PANIC=y
CONFIG_ESP_TASK_WDT_TIMEOUT_S=5
```

---

## 6. Bảng tổng hợp Priority & Stack

| Task | Priority | Stack (bytes) | Chu kỳ | Ghi chú |
|------|----------|--------------|--------|---------|
| CommTask | 4 | 4096 | Event (uart_read_bytes) | Cao nhất — phản hồi lệnh từ Pi |
| PIDTask | 3 | 4096 | 500ms tuyệt đối | Không bao giờ bị SensorTask block |
| SensorTask | 2 | 8192 | 2000ms | Stack lớn hơn do I2C + bit-bang DHT22 |
| LoggerTask | 2 | 4096 | 2000ms | Cùng priority SensorTask — round-robin |
| DisplayTask | 1 | 4096 | 2000ms | Thấp nhất — không ảnh hưởng safety |
