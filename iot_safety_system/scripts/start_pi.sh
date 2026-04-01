#!/bin/bash
# start_pi.sh - Khởi động Edge Gateway trên Raspberry Pi 3B+
set -e

APP_DIR="$(cd "$(dirname "$0")/../src/edge_gateway" && pwd)"
cd "$APP_DIR"

# 1. Kiểm tra quyền phần cứng trước khi chạy Python để khỏi tốn thời gian crash
UART_DEF="/dev/ttyAMA0"
if [ ! -r "$UART_DEF" ] || [ ! -w "$UART_DEF" ]; then
    echo "[CẢNH BÁO] Không có quyền đọc/ghi trên $UART_DEF!"
    echo ">> Hãy chắc chắn bạn đã chạy: sudo usermod -a -G dialout \$USER"
    echo ">> (Cần logout và login lại để có hiệu lực)"
fi

echo "[INFO] Kiểm tra môi trường Python..."
if [ ! -d "venv" ]; then
    echo "[INFO] Đang tạo Virtual Environment và cài thư viện..."
    python3 -m venv venv
    source venv/bin/activate
    pip install --upgrade pip
    pip install -r requirements.txt
else
    source venv/bin/activate
fi

# 2. Gán biến môi trường an toàn tuyệt đối
export UART_PORT="${UART_PORT:-$UART_DEF}"
export FLASK_PORT="${FLASK_PORT:-5000}"
export DB_PATH="${DB_PATH:-$APP_DIR/sensor.db}"
export MODEL_PATH="${MODEL_PATH:-$APP_DIR/models/model.tflite}"

echo "======================================================"
echo "[INFO] Cấu hình hệ thống:"
echo "       UART  = $UART_PORT"
echo "       Flask = Port $FLASK_PORT"
echo "       DB    = $DB_PATH"
echo "======================================================"

# 3. Khởi chạy
python3 app_main.py