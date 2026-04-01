# FreeRTOS Task Design — STM32F407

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
| `UART2_TX` (USART2 TX) | `xUartTxMutex` | LoggerTask, CommTask (ACK) | — |
| Bus I2C1 | Tách vật lý | SensorTask (CCS811) | — |
| Bus I2C2 | Tách vật lý | DisplayTask (OLED) | — |

> **Lý do tách I2C:** CCS811 và SSD1306 không tranh chấp bus, loại bỏ hoàn toàn nhu cầu mutex cho I2C.

---

## 3. Chi tiết 5 Task Cốt lõi

### 3.1. SensorTask — Priority 2

- **Chu kỳ:** 1000ms (`vTaskDelay(pdMS_TO_TICKS(1000))`)
- **Ngoại vi:** DHT22 (bit-bang PA4), CCS811 (I2C1 — PB6/PB7), LDR (ADC1 CH1 — PA1)
- **Giới hạn timeout HAL:** Mỗi lần gọi `HAL_I2C_*` phải dùng timeout tối đa 50ms. Nếu timeout → giữ giá trị cũ, không treo task.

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

- **Kiểu:** Event-driven — **KHÔNG** dùng vTaskDelay.
- **Cơ chế đánh thức:** ISR UART2_RX gọi `vTaskNotifyGiveFromISR()` khi bắt được `\n`. CommTask chờ bằng `ulTaskNotifyTake(pdTRUE, portMAX_DELAY)`.
- **Stack:** 256 Words. Không dùng `sscanf` trong task này — tự parse thủ công.

**Luồng:**
```
ulTaskNotifyTake(pdTRUE, portMAX_DELAY)  ← Block, chờ ISR đánh thức
→ Copy ring buffer vào local char array
→ verify_checksum()  → fail: drop, tiếp tục
→ Parse ACTION và VALUE
→ xSemaphoreTake(xConfigMutex, pdMS_TO_TICKS(50))
→ Cập nhật SystemConfig
→ xSemaphoreGive(xConfigMutex)
→ Gửi ACK frame qua UART (xUartTxMutex)
```

**ISR UART2_RX (không phải task):**
```c
// Trong HAL_UART_RxCpltCallback hoặc IRQHandler
ring_buffer_push(byte);
if (byte == '\n') {
    BaseType_t xHigherPriorityTaskWoken = pdFALSE;
    vTaskNotifyGiveFromISR(xCommTaskHandle, &xHigherPriorityTaskWoken);
    portYIELD_FROM_ISR(xHigherPriorityTaskWoken);
}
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
__HAL_TIM_SET_COMPARE(&htim3, TIM_CHANNEL_1, (uint32_t)(output * MAX_CCR / 100));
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
→ HAL_UART_Transmit()
→ xSemaphoreGive(xUartTxMutex)
→ HAL_IWDG_Refresh(&hiwdg)   ← IWDG kick ở đây
```

---

### 3.5. DisplayTask — Priority 1 (Thấp nhất)

- **Chu kỳ:** 2000ms.
- **Ngoại vi:** SSD1306 qua I2C2 (PB10/PB11) — tách hoàn toàn khỏi I2C1 của cảm biến.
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
| Prescaler | `/256` |
| Reload value | Tính để timeout = **5 giây** |
| Nơi kick | `LoggerTask`, cuối mỗi chu kỳ 2s |
| Kết quả khi timeout | MCU reset toàn bộ → FreeRTOS khởi động lại → Relay và PWM về trạng thái mặc định (an toàn) |

> **Lý do chọn LoggerTask để kick:** LoggerTask là task cuối cùng trong chuỗi đọc cảm biến → xử lý → gửi. Nếu bất kỳ bước nào trên chuỗi bị treo, LoggerTask không thể hoàn thành → watchdog hết hạn → reset an toàn.

---

## 5. Cấu hình FreeRTOS bắt buộc (`FreeRTOSConfig.h`)

```c
#define configUSE_PREEMPTION                    1
#define configUSE_TIME_SLICING                  1
#define configSUPPORT_STATIC_ALLOCATION         1
#define configSUPPORT_DYNAMIC_ALLOCATION        0   /* Cấm hoàn toàn heap động */
#define configCHECK_FOR_STACK_OVERFLOW          2   /* Bắt stack overflow ngay */
#define configUSE_MUTEXES                       1
#define configUSE_TASK_NOTIFICATIONS            1   /* Cho vTaskNotifyGiveFromISR */
#define configTICK_RATE_HZ                      1000
#define configMAX_PRIORITIES                    5
```

---

## 6. Bảng tổng hợp Priority & Stack

| Task | Priority | Stack (Words) | Chu kỳ | Ghi chú |
|------|----------|---------------|--------|---------|
| CommTask | 4 | 256 | Event (ISR) | Cao nhất — phản hồi lệnh từ Pi |
| PIDTask | 3 | 256 | 500ms tuyệt đối | Không bao giờ bị SensorTask block |
| SensorTask | 2 | 512 | 1000ms | Stack lớn hơn do I2C + bit-bang |
| LoggerTask | 2 | 256 | 2000ms | Cùng priority SensorTask — round-robin |
| DisplayTask | 1 | 256 | 2000ms | Thấp nhất — không ảnh hưởng safety |
