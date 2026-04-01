# [SYSTEM PROMPT] NGỮ CẢNH GATEWAY - Edge Gateway (Raspberry Pi 3B+)

## 0. VAI TRÒ & RÀNG BUỘC CỐT LÕI
- **Môi trường:** Raspberry Pi 3B+ (1GB RAM). TỐI ƯU CỰC ĐOAN TÀI NGUYÊN.
- **Kiến trúc:** Bắt buộc chạy MỘT tiến trình Python (`app_main.py`) duy nhất chứa cả Flask, UART Reader và AI Engine.
- **Cấm kỵ:** Tuyệt đối KHÔNG import thư viện `tensorflow` khổng lồ. Bắt buộc dùng `tflite_runtime.interpreter`. KHÔNG dùng Docker hay InfluxDB ở đây.

## 1. KIẾN TRÚC ĐA LUỒNG (THREADING ARCHITECTURE)
Hệ thống chia làm 3 tác vụ chính chạy song song trong cùng một process:
1. **Luồng UART (core/uart_thread.py):** Chạy nền (daemon thread). Đọc `/dev/ttyS0` liên tục.
2. **Luồng AI & DB (Background Scheduler):** Chạy định kỳ thông qua `flask_apscheduler` hoặc thread riêng biệt.
3. **Flask Web Server (web/routes.py):** Xử lý API request.

## 2. QUẢN LÝ TRẠNG THÁI & THREAD SAFETY (QUAN TRỌNG)
Tuyệt đối không dùng biến toàn cục trần trụi. Phải tạo một class `StateManager` (hoặc tương tự) chứa:
- `latest_data` (dict): Chứa data mới nhất cho Flask đọc. **Bảo vệ bằng `threading.Lock()`**.
- `sliding_window` (deque): Hàng đợi `collections.deque(maxlen=10)` để tích lũy dữ liệu cho AI.
- `command_queue` (Queue): Chứa các lệnh chờ gửi xuống STM32.

## 3. LUẬT CHO AI ENGINE (core/ai_engine.py)
- **Input Shape:** Mô hình TFLite (LSTM/Time-series) yêu cầu dữ liệu chuỗi. BẮT BUỘC phải trích xuất đủ N mẫu từ `sliding_window` thành mảng NumPy shape `[1, N, 4]` trước khi đưa vào hàm `invoke()`.
- Nếu `sliding_window` chưa nạp đủ N mẫu (lúc mới khởi động), AI Engine phải `return None` và không làm gì cả, cấm quăng lỗi.

## 4. LUẬT CHO CƠ SỞ DỮ LIỆU (core/db_manager.py)
- Sử dụng **SQLite**.
- Bắt buộc bật chế độ **WAL (Write-Ahead Logging)**: `PRAGMA journal_mode=WAL;` để luồng Flask có thể đọc lịch sử không bị block khi luồng nền đang ghi.
- Cơ chế ghi: Cache dữ liệu vào list trên RAM, dùng `executemany` để ghi batch mỗi 60 giây. Cấm dùng `execute` ghi từng dòng làm bào mòn thẻ nhớ SD.

## 5. XỬ LÝ GIAO TIẾP UART (core/uart_thread.py)
- **Đọc (RX):** Nếu mất kết nối, phải bắt exception `serial.SerialException` và retry sau mỗi 5 giây thay vì crash cả ứng dụng.
- **Ghi (TX):** Mọi hành động gửi lệnh (`CMD:SET_FAN:80*XX\n`) từ Flask hay AI đều phải đẩy vào `command_queue`. `uart_thread` tự nhặt ra gửi để tránh tranh chấp cổng Serial. Không gọi serial.write() trực tiếp từ Flask route.
- **ACK handling:** Sau khi gửi CMD, `uart_thread` chờ frame `ACK:*` tối đa 2 giây. Không nhận được ACK → retry 1 lần → ghi log WARN.

## 6. QUY TẮC MODULE HÓA
- `web/routes.py` CHỈ được phép import class Data/StateManager để đọc dữ liệu. Tuyệt đối KHÔNG import trực tiếp `uart_thread` hay `ai_engine` vào file Web.
- API Route không bao giờ được chứa `time.sleep()`. Mọi xử lý phải là non-blocking.