#!/bin/bash
# flash_esp32.sh - Nạp firmware lên ESP32 qua USB + PlatformIO (espidf framework)
set -e

FIRMWARE_DIR="$(cd "$(dirname "$0")/../src/sensor_node" && pwd)"

command -v pio &>/dev/null || { echo "[ERROR] PlatformIO chưa cài đặt. Chạy: pip install platformio"; exit 1; }

echo "[INFO] Đang biên dịch và nạp firmware cho ESP32..."
cd "$FIRMWARE_DIR"

# Dọn dẹp build cũ
echo "[INFO] Dọn dẹp file build cũ..."
pio run --target clean

# Nạp firmware qua USB (esptool)
echo "[INFO] Đang nạp code qua USB (esptool)..."
pio run --target upload --environment esp32dev

echo "====================================="
echo "[SUCCESS] Flash ESP32 hoàn tất thành công!"
echo "====================================="

read -p "Cậu có muốn mở Serial Monitor để xem log UART ngay bây giờ không? (y/n): " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]
then
    echo "[INFO] Đang mở Serial Monitor (Baudrate: 115200)..."
    pio device monitor -b 115200
else
    echo "[INFO] Đã thoát. Hãy nhớ kiểm tra log nếu hệ thống không chạy."
fi
