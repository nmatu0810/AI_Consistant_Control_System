#!/bin/bash
# Script cài đặt Hardware Watchdog (BCM2835) cho Raspberry Pi 3B+
# Chạy script này bằng quyền sudo trên Raspberry Pi: sudo bash install_pi_watchdog.sh

echo "1. Đang kích hoạt kernel module bcm2835_wdt..."
echo "bcm2835_wdt" | sudo tee -a /etc/modules
sudo modprobe bcm2835_wdt

echo "2. Đang cài đặt Watchdog Daemon..."
sudo apt-get update
sudo apt-get install watchdog -y

echo "3. Đang cấu hình /etc/watchdog.conf..."
# Xóa comment để kích hoạt cấu hình
sudo sed -i 's/#watchdog-device/watchdog-device/g' /etc/watchdog.conf
sudo sed -i 's/#max-load-1\t\t= 24/max-load-1\t\t= 24/g' /etc/watchdog.conf

# Thêm cấu hình khởi động lại Pi nếu iot_gateway.service bị treo quá lâu
# (Chỉ dùng nếu bạn muốn HW Watchdog reset cứng Pi khi gateway chết)
# echo "watchdog-timeout = 15" | sudo tee -a /etc/watchdog.conf

echo "4. Khởi động và kích hoạt Watchdog Service..."
sudo systemctl enable watchdog
sudo systemctl start watchdog

echo "Hoàn tất! Raspberry Pi 3B+ của bạn đã được bảo vệ bởi Hardware Watchdog."
echo "Để kiểm tra trạng thái, chạy lệnh: sudo systemctl status watchdog"
