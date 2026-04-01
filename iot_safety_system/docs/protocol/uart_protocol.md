# UART Protocol - STM32F407 <-> Raspberry Pi

## 1. Thông số vật lý

| Tham số | Giá trị |
|---------|---------|
| Baud rate | 115200 |
| Format | 8N1 (8 data bits, No parity, 1 stop bit) |
| Connector | STM32 USART2 (PA2=TX, PA3=RX) ↔ Pi `/dev/ttyS0` hoặc `/dev/ttyAMA0` |
| Frame limit | Tối đa 128 bytes/frame |
| Voltage level | 3.3V TTL (cả hai phía đều 3.3V — KHÔNG cần level shifter) |

---

## 2. Cấu trúc Frame — Quy tắc bất biến

```
[HEADER]:[FIELD1]:[FIELD2]:...:[FIELDn]*[XOR_HEX]\n
```

| Ký tự | Vai trò |
|-------|---------|
| `:` | Ngăn cách giữa các trường |
| `*` | Phân tách payload và checksum |
| `[XOR_HEX]` | 2 ký tự ASCII hex, viết hoa (VD: `4A`, `FF`) |
| `\n` (0x0A) | Byte kết thúc frame — bắt buộc |

---

## 3. Chiều STM32 → Pi — Telemetry Data

Gửi định kỳ mỗi **2 giây** từ `LoggerTask`.

### Cú pháp:

```
DATA:<TEMP>:<HUM>:<CO2>:<LIGHT>:<FAN_DUTY>:<LED_STATUS>*<XOR>\n
```

### Ví dụ:

```
DATA:25.3:60.1:412:2048:75:1*6B\n
```

### Bảng trường:

| Field | Kiểu | Range | Mô tả |
|-------|------|-------|-------|
| `TEMP` | float, 1 chữ số thập phân | -40.0 ~ 85.0 | Nhiệt độ (°C) |
| `HUM` | float, 1 chữ số thập phân | 0.0 ~ 100.0 | Độ ẩm (%RH) |
| `CO2` | uint16 decimal | 400 ~ 8192 | Nồng độ CO2 (ppm) |
| `LIGHT` | uint16 decimal | 0 ~ 4095 | Giá trị ADC 12-bit thô của LDR |
| `FAN_DUTY` | uint8 decimal | 0 ~ 100 | % PWM đang băm cho quạt |
| `LED_STATUS` | uint8 decimal | 0 hoặc 1 | 1 = Đèn bật, 0 = Đèn tắt |
| `XOR` | 2 ký tự ASCII hex | 00 ~ FF | XOR checksum (viết hoa) |

---

## 4. Chiều Pi → STM32 — Command

Gửi khi AI phát hiện bất thường hoặc user thao tác trên Web Dashboard.

### Cú pháp:

```
CMD:<ACTION>:<VALUE>*<XOR>\n
```

### Ví dụ:

```
CMD:SET_FAN:80*5B\n
CMD:SET_LED:1*2C\n
CMD:SET_TEMP:28.0*7A\n
CMD:PING:0*31\n
```

### Bảng Action — Chốt cứng, không dùng tên khác:

| ACTION | Kiểu VALUE | Range | Mô tả |
|--------|-----------|-------|-------|
| `SET_FAN` | uint8 | 0 ~ 100 | Ghi đè duty cycle PWM quạt |
| `SET_LED` | uint8 | 0 hoặc 1 | Bật / tắt đèn khẩn cấp qua Relay |
| `SET_TEMP` | float | 10.0 ~ 60.0 | Cập nhật Setpoint cho vòng lặp PID |
| `PING` | uint8 (= 0) | 0 | Kiểm tra STM32 còn phản hồi không |

---

## 5. Cơ chế ACK từ STM32 → Pi

Sau mỗi `CMD` nhận được hợp lệ (đúng format + checksum pass), STM32 **bắt buộc** phản hồi một frame ACK trong vòng **500ms**:

### Cú pháp:

```
ACK:<ACTION>:<VALUE>*<XOR>\n
```

### Ví dụ:

```
ACK:SET_FAN:80*1D\n
ACK:PING:0*44\n
```

### Quy tắc xử lý phía Pi:

- Pi chờ ACK tối đa **2 giây** sau khi gửi CMD.
- Nếu không nhận được ACK hoặc ACK sai checksum → **retry 1 lần**.
- Sau 2 lần thất bại → ghi log `WARN:CMD_NO_ACK:<ACTION>`, cập nhật `uart_connected = False` trên Dashboard.
- **Không retry vô hạn** để tránh bão lệnh khi STM32 bị treo.

---

## 6. Thuật toán Checksum (XOR)

Áp dụng **cả hai chiều** (Pi và STM32).

**Quy tắc:** XOR toàn bộ byte ASCII từ ký tự đầu tiên của frame cho đến **ngay trước** dấu `*`.

### Ví dụ tính tay:

Frame: `DATA:25.3:60.1:412:2048:75:1`
→ XOR lần lượt từng byte ASCII của chuỗi trên → kết quả là giá trị hex 2 ký tự.

### Hàm C trên STM32 — Manual Parser (KHÔNG dùng sscanf):

```c
/**
 * @brief  Tính XOR của payload (từ đầu đến trước dấu '*')
 *         và so sánh với checksum nhận được.
 * @param  frame  Con trỏ đến chuỗi frame đã null-terminated.
 * @retval 1 nếu checksum hợp lệ, 0 nếu không hợp lệ hoặc frame lỗi format.
 */
uint8_t verify_checksum(const char *frame)
{
    if (frame == NULL) return 0;

    /* Bước 1: Tính XOR từ đầu đến trước dấu '*' */
    uint8_t calculated = 0;
    const char *ptr = frame;
    while (*ptr != '\0' && *ptr != '*') {
        calculated ^= (uint8_t)(*ptr);
        ptr++;
    }

    /* Bước 2: Kiểm tra dấu '*' có tồn tại không */
    if (*ptr != '*') return 0;
    ptr++; /* Trỏ đến ký tự hex thứ nhất */

    /* Bước 3: Parse 2 ký tự hex thủ công — KHÔNG dùng sscanf */
    uint8_t received = 0;

    for (uint8_t i = 0; i < 2; i++) {
        char c = *ptr++;
        uint8_t nibble;
        if      (c >= '0' && c <= '9') nibble = (uint8_t)(c - '0');
        else if (c >= 'A' && c <= 'F') nibble = (uint8_t)(c - 'A' + 10);
        else if (c >= 'a' && c <= 'f') nibble = (uint8_t)(c - 'a' + 10);
        else return 0; /* Ký tự không phải hex hợp lệ → báo lỗi ngay */
        received = (uint8_t)((received << 4) | nibble);
    }

    /* Bước 4: So sánh */
    return (calculated == received) ? 1 : 0;
}
```

---

## 7. Cơ chế xử lý lỗi (Fault Tolerance)

### Phía STM32:

| Tình huống | Hành động |
|------------|-----------|
| Buffer RX > 128 bytes chưa thấy `\n` | Xóa toàn bộ buffer (flush), reset parser state |
| Checksum sai trên CMD nhận được | Drop frame, **không thay đổi** Setpoint PID, không gửi ACK |
| `HAL_UART_Transmit` timeout | Bỏ qua lần gửi đó, LoggerTask tiếp tục chu kỳ tiếp theo |

### Phía Pi:

| Tình huống | Hành động |
|------------|-----------|
| Frame DATA sai checksum | Drop frame, giữ nguyên `latest_data` trên RAM |
| Không nhận frame `DATA` trong 10 giây | Set cờ `uart_disconnected = True`, hiển thị cảnh báo trên Dashboard |
| `serial.SerialException` (mất kết nối USB/UART) | Retry sau mỗi 5 giây, **không crash** tiến trình |
| CMD không nhận được ACK sau 2 giây | Retry 1 lần, sau đó ghi log WARN và dừng |
