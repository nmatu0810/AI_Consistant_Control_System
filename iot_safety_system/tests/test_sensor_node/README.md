# Test Sensor Node (Pure C)

Unit test cho firmware C thuần của vi điều khiển STM32F407, sử dụng framework **Unity** được tích hợp sẵn trong PlatformIO.

## Cách chạy Test

1. **Test thuật toán nội bộ (Native PC):** Kiểm tra các logic toán học (Vòng lặp PID, Tính Checksum, Parse chuỗi UART) ngay trên CPU của máy tính, không cần cắm board.
```bash
cd src/sensor_node
pio test -e native
(Lưu ý: Yêu cầu cập nhật platformio.ini thêm môi trường [env:native])

Test trên mạch thật (Hardware-in-the-Loop):
Nạp test firmware xuống bo mạch STM32F407 để kiểm tra cấu hình thanh ghi hoặc ngắt (Interrupt). Yêu cầu cắm cáp ST-Link.

Bash
cd src/sensor_node
pio test -e disco_f407vg
Kỷ luật Kiểm thử
KHÔNG DÙNG C++: Toàn bộ file test bắt buộc phải là đuôi .c và tuân thủ chuẩn C99/C11.

Tách bạch Logic và Phần cứng: Code muốn test được trên môi trường native thì không được dính chặt vào các hàm HAL_*. Các hàm giao tiếp I2C/UART thực tế phải được bọc lại hoặc có cơ chế MOCK.

Cấu trúc một bài test cơ bản phải #include <unity.h> và có 2 hàm bắt buộc: setUp() và tearDown().