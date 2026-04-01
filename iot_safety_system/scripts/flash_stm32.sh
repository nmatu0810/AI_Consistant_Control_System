#!/bin/bash
# flash_stm32.sh - Nạp firmware lên STM32F407 qua ST-Link + PlatformIO
set -e

FIRMWARE_DIR="$(cd "$(dirname "$0")/../src/sensor_node" && pwd)"

command -v pio &>/dev/null || { echo "[ERROR] PlatformIO chưa cài đặt. Chạy: pip install platformio"; exit 1; }

echo "[INFO] Đang biên dịch và nạp firmware cho STM32F407..."
cd "$FIRMWARE_DIR"

# Dọn dẹp build cũ để tránh những lỗi cache ngớ ngẩn của C/C++
echo "[INFO] Dọn dẹp file build cũ..."
pio run --target clean

# Nạp firmware
echo "[INFO] Đang nạp code qua ST-Link..."
pio run --target upload --environment disco_f407vg

echo "====================================="
echo "[SUCCESS] Flash hoàn tất thành công!"
echo "====================================="

# Khuyến mãi thêm cái UX cho kỹ sư nhúng
read -p "Cậu có muốn mở Serial Monitor để xem log UART ngay bây giờ không? (y/n): " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]
then
    echo "[INFO] Đang mở Serial Monitor (Baudrate: 115200)..."
    # Giả định baudrate 115200 theo đúng chuẩn uart_protocol.md của cậu
    pio device monitor -b 115200
else
    echo "[INFO] Đã thoát. Hãy nhớ kiểm tra log nếu hệ thống không chạy."
fi