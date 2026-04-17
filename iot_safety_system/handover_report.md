# BẢN BÀN GIAO DỰ ÁN — AI-Assisted IoT Safety System

> **Thời điểm bàn giao:** 2026-04-02  
> **Người bàn giao:** Antigravity AI  
> **Mục đích:** Chuyển giao đầy đủ bối cảnh để AI tiếp quản không gãy mạch

---

## 1. TỔNG QUAN DỰ ÁN

**Tên:** IoT Safety System — Hệ thống giám sát và kiểm soát môi trường an toàn.  
**Mô tả:** Hệ thống nhúng AI-Assisted gồm 2 tầng:
- **Tầng 1 — Sensor Node:** Vi điều khiển **STM32F407VGT6 Discovery** thu thập dữ liệu cảm biến, chạy vòng điều khiển PID quạt tản nhiệt, giao tiếp UART với Gateway.
- **Tầng 2 — Edge Gateway:** **Raspberry Pi** nhận dữ liệu từ STM32 qua UART, chạy model AI (LSTM TFLite) dự đoán môi trường, đẩy dữ liệu lên Cloud/Dashboard.

**Workspace chính:** `d:\VKU\DACN1\iot_safety_system\`  
**Thư mục Sensor Node:** `src/sensor_node/`  
**Thư mục Gateway AI:** `src/edge_gateway/`

---

## 2. TIẾN ĐỘ CÁC PHASE

| Phase | Tên | Trạng thái |
|:---:|:---|:---:|
| Phase 4 | Training & Tối ưu hóa Model AI (LSTM → TFLite) | ✅ XONG |
| Phase 1 | Firmware STM32 Sensor Node | ✅ XONG |
| Phase 2 | Python Gateway trên Raspberry Pi | ⏳ CHƯA BẮT ĐẦU |
| Phase 3 | Dashboard & Cloud | ⏳ CHƯA BẮT ĐẦU |

---

## 3. PHASE 4 — MODEL AI (ĐÃ HOÀN THÀNH)

- Model LSTM Keras (`.h5`) đã convert thành công → `model_dynamic.tflite` (56.7 KB).
- **Kỹ thuật chốt:** Dùng `unroll=True` trong lớp LSTM để rã vòng lặp, tránh lỗi Flex Delegate của TFLite runtime trên ARM.
- **File cuối cùng:** `src/edge_gateway/models/model_dynamic.tflite` — đây là "bộ não" để deploy lên Pi, không được xóa.
- Script convert nằm tại: `tools/training/export_tflite.py`

---

## 4. PHASE 1 — FIRMWARE STM32 (ĐÃ HOÀN THÀNH)

### 4.1. Cấu hình Build (platformio.ini)
- **Board:** `disco_f407vg` (STM32F407VGT6, 168MHz, 128KB RAM, 1MB Flash)
- **Framework:** `stm32cube` (HAL)
- **FreeRTOS:** `linlin-study/FreeRTOS-Kernel@^10.4.4-1` ← **Bắt buộc dùng version này**, các version cũ của `mincrmatt12/STM32Cube Middleware-FreeRTOS` bị lỗi VFP ARM IT Block với GCC 7.2.1.
- **Kết quả build:** Flash 39KB / 1MB (3.8%), RAM 9.8KB / 128KB (7.5%) — ✅ BUILD THÀNH CÔNG

### 4.2. Kiến trúc FreeRTOS — 5 Task Tĩnh

| Task | Độ ưu tiên | Chức năng |
|:---|:---:|:---|
| `SensorTask` | 3 | Đọc DHT22 (1-Wire PA4), CCS811 I2C1, LDR ADC1 mỗi 1 giây |
| `CommTask` | 4 | Nhận lệnh UART từ Pi/PC qua ISR Ring Buffer |
| `PIDTask` | 3 | Điều khiển PID quạt (Anti-windup) → PWM TIM3_CH1 PA6 |
| `DisplayTask` | 2 | Hiển thị OLED (SPI hoặc I2C2) |
| `LoggerTask` | 2 | Gửi DATA frame UART lên Pi mỗi 2 giây + Kick IWDG |

**Chính sách bộ nhớ bất di bất dịch:**
- `configSUPPORT_DYNAMIC_ALLOCATION = 0` — TUYỆT ĐỐI không malloc
- Tất cả Task, Mutex đều tạo bằng `xTaskCreateStatic` / `xSemaphoreCreateMutexStatic`

### 4.3. Giao Thức UART (uart_protocol.c)

**Khuôn khung Frame chuẩn:** `PAYLOAD*CHECKSUM\n`  
**Checksum:** XOR 1-byte toàn bộ phần PAYLOAD, encode HEX 2 ký tự (uppercase).

- **STM32 → Pi (LoggerTask phát):**  
  `DATA:28.5:62.3:450:1500:75:0*4F\n`  
  *(Nhiệt độ °C : Độ ẩm %RH : CO2 ppm : Ánh sáng ADC : Duty quạt % : Relay 0/1)*

- **Pi → STM32 (CommTask nhận):**  
  `CMD:SET_TEMP:26.0*2A\n`  
  Các action hợp lệ: `SET_TEMP`, `SET_FAN` (0-100), `SET_LED` (0/1), `PING`

- **STM32 → Pi (CommTask phản hồi):**  
  `ACK:SET_TEMP:26.0*3B\n`

**Cơ chế nhận:** Byte-by-byte ISR → Ring Buffer 256 byte → Notify CommTask khi nhận `\n`.

### 4.4. Sơ Đồ Chân Phần Cứng (Đã Chốt)

| Chân STM32 | Chức năng | Thiết bị đầu kia |
|:---:|:---|:---|
| `PA1` | ADC1_IN1 | AO — Module LDR quang trở |
| `PA2` | USART2_TX | RX của PC/Raspberry Pi |
| `PA3` | USART2_RX | TX của PC/Raspberry Pi |
| `PA4` | GPIO 1-Wire | DATA — DHT22 |
| `PA5` | SPI1_SCK | D0/CLK — OLED 7 chân |
| `PA6` | TIM3_CH1 PWM 25kHz | ENA — L298N (rút jumper ENA trước) |
| `PA7` | SPI1_MOSI | D1/MOSI — OLED 7 chân |
| `PB0` | GPIO OUT | RES — OLED 7 chân |
| `PB1` | GPIO OUT | DC — OLED 7 chân |
| `PB2` | GPIO OUT | CS — OLED 7 chân |
| `PB6` | I2C1_SCL | SCL — CCS811 CO2 |
| `PB7` | I2C1_SDA | SDA — CCS811 CO2 |
| `PD0` | GPIO OUT | IN — Relay 5V |

**Lưu ý L298N:**  
- ENA → PA6 (PWM). Rút chốt nhựa jump trên ENA trước.  
- IN1 → 3V3, IN2 → GND (cố định chiều quay).  
- GND của L298N/nguồn 12V **phải nối chung** với GND của STM32.  
- OUT1 & OUT2 → 2 dây quạt.

**Lưu ý CCS811:** Bắt buộc VCC = 3.3V, cắm 5V sẽ cháy IC ngay.

### 4.5. Các Lỗi Đã Giải Quyết

| Lỗi | Nguyên nhân gốc | Giải pháp |
|:---|:---|:---|
| `ValueError: FreeRTOSConfig.h` | Plugin `mincrmatt12` parse path sai trên Windows | Bỏ plugin cũ, dùng `linlin-study/FreeRTOS-Kernel@^10.4.4-1` |
| `vstmdbeq / IT block Error` | GCC ARM không hỗ trợ lệnh FPU trong IT block (port.c FreeRTOS cũ) | Nâng FreeRTOS lên 10.4.4 |
| `cannot find -lD:\..._printf_float` | PlatformIO phân tích sai `-u _printf_float` thành lib name | Đổi sang `-Wl,-u_printf_float` |
| `VFP register mismatch linker` | Cờ `-mfpu` bị set hai lần (PlatformIO platform đã tự set) | Xóa `-mthumb -mfpu -mfloat-abi` khỏi build_flags |
| `SensorState has no member 'temp_setpoint'` | Nhầm struct field (field nằm ở `SystemConfig_t`) | Đổi init sang `.temperature = 0` |
| Warnings `s_stack` unused | Biến stack tĩnh khai báo thừa trong từng task .c | Xóa, chỉ khai báo trong main.c |

---

## 5. CÔNG CỤ HỖ TRỢ ĐÃ TẠO

- **`tools/simulator/stm_uart_tester.py`** — Script Python test giao tiếp UART từ Windows PC, build & verify checksum frame, gửi lệnh `CMD:FAN:80`, đọc `DATA:...` từ STM32. Cần cài: `pip install pyserial`.

---

## 6. VẤN ĐỀ CHƯA GIẢI QUYẾT / CẦN LÀM TIẾP

> [!IMPORTANT]
> **Blocker hiện tại:** User phản ánh kết nối UART giữa STM32 và PC không nhận được data.

**Nguyên nhân cần điều tra (theo thứ tự ưu tiên):**
1. **FreeRTOS chưa chạy được:** Nếu board bị IWDG reset loop (5 giây), LoggerTask không kịp gửi data. Cần kiểm tra xem board có bị reset liên tục không (LED nhấp nháy lạ).
2. **USART2 chưa enable clock:** Hàm `MX_USART2_Init()` đã có `__HAL_RCC_USART2_CLK_ENABLE()` nhưng cần xác nhận ISR handler `USART2_IRQHandler` đã được gọi đúng.

**Cách test nhanh:** Chạy `tools/simulator/stm_uart_tester.py`, chọn đúng COM port, gõ lệnh `PING:1` xem có nhận `ACK:PING:1*XX` không.

**Phase tiếp theo sau khi UART thông:**
- Phase 2: Viết Python script trên Raspberry Pi để nhận UART, feed dữ liệu vào `model_dynamic.tflite`, publish kết quả lên MQTT.
- Phase 3: Dashboard (Node-RED hoặc Grafana) visualize dữ liệu real-time.

---

## 7. CẤU TRÚC THƯ MỤC QUAN TRỌNG

```
iot_safety_system/
├── src/
│   ├── sensor_node/              ← Firmware STM32 (PlatformIO project)
│   │   ├── platformio.ini        ← Cấu hình build (FreeRTOS 10.4.4)
│   │   └── src/
│   │       ├── main.c            ← Init, Task creation, Clock 168MHz
│   │       ├── FreeRTOSConfig.h  ← Static-only, No heap
│   │       ├── shared_types.h    ← SensorState_t, SystemConfig_t
│   │       ├── uart_protocol.c   ← Frame builder & checksum XOR
│   │       ├── logger_task.c     ← Gửi DATA + Kick IWDG
│   │       ├── comm_task.c       ← Nhận CMD qua ISR Ring Buffer
│   │       ├── sensor_task.c     ← DHT22, CCS811, LDR
│   │       └── pid_task.c        ← PID Anti-windup → PWM quạt
│   └── edge_gateway/
│       └── models/
│           └── model_dynamic.tflite  ← Model AI cuối cùng, 56.7KB
└── tools/
    ├── simulator/
    │   └── stm_uart_tester.py    ← Test UART từ Windows PC
    └── training/
        └── export_tflite.py      ← Script convert LSTM → TFLite
```
