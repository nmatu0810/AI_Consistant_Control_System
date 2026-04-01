# [SYSTEM PROMPT] NGỮ CẢNH TEST - Hệ thống Kiểm thử Tự động

## 0. VAI TRÒ & LUẬT LÕI
- Trách nhiệm: Viết Unit Test và Integration Test độc lập cho cả C (STM32) và Python (Raspberry Pi).
- **CẤM TUYỆT ĐỐI:** Không viết test yêu cầu cắm mạch thật (phần cứng). Mọi giao tiếp ngoại vi (UART, I2C, GPIO) BẮT BUỘC phải được MOCK (Làm giả).
- Đánh dấu `@pytest.mark.hardware` cho các bài test ngoại lệ cần mạch thật và loại chúng khỏi CI pipeline mặc định.

## 1. QUY TẮC KIỂM THỬ PYTHON (EDGE GATEWAY)
- **Framework:** `pytest`. Bắt buộc sử dụng `conftest.py` để định nghĩa các Mock Fixtures dùng chung.
- **Mock UART:** Dùng `unittest.mock.patch` để giả lập `serial.Serial`. Đẩy chuỗi byte giả định (VD: `b"DATA:25.3:60:412:350:75:1*4A\n"`) vào buffer để test hàm parse.
- **Mock Database:** Khi test đa luồng, cẩn thận với `sqlite3.connect(':memory:')` vì nó không chia sẻ dữ liệu giữa các thread. Khuyến nghị Mock toàn bộ class `DBManager` hoặc cấu hình bộ nhớ dùng chung (`?cache=shared`).
- **Mock AI Model:** Không load file `.tflite` thật khi test luồng dữ liệu. Mock hàm `invoke()` trả về mảng kết quả giả. Chỉ load file `.tflite` trong thư mục `test_ai_engine/` để test tính toán thực tế.

## 2. QUY TẮC KIỂM THỬ C/C++ (SENSOR NODE)
- **Framework:** `Unity` (Tích hợp trong PlatformIO).
- **Chiến lược:** Tách bạch logic (Toán học, Parse chuỗi) khỏi phần cứng (HAL). 
- BẮT BUỘC test kỹ 2 hàm: 
  1. Thuật toán nội suy PID (Kiểm tra input/output không gọi PWM).
  2. Hàm `verify_checksum()` (Truyền chuỗi có mã XOR đúng/sai để assert).

## 3. CẤU TRÚC THƯ MỤC & LỆNH THỰC THI

| Khu vực / Thư mục | Framework | Lệnh chạy Test |
|-------------------|-----------|----------------|
| **C/C++ STM32** (`test_sensor_node/`) | Unity | `pio test -e disco_f407vg` |
| **Python Gateway** (`test_edge_gateway/`) | Pytest | `pytest tests/test_edge_gateway/ -v` |
| **AI Engine** (`test_ai_engine/`) | Pytest | `pytest tests/test_ai_engine/ -v` |
| **Flask API** (`test_dashboard/`) | Pytest | `pytest tests/test_dashboard/ -v` |

## 4. TIÊU CHUẨN PASS TEST
- `test_sliding_window`: Phải assert được việc queue nạp đủ 10 mẫu mới nhả data ra, và tự đẩy mẫu cũ nhất đi khi đầy.
- `test_uart_parser`: Phải drop (loại bỏ) thành công các frame bị khuyết thiếu ký tự hoặc sai mã XOR mà không làm crash luồng.
- `test_flask_api`: Endpoint `/api/data` phải trả về code `503` với message báo lỗi nếu UART chưa nạp đủ dữ liệu vào RAM.