#!/bin/bash
# Cài đặt Edge Gateway trên Raspberry Pi 3B+ (armv7l)
# Chạy: bash install_pi.sh

set -e

echo "=== Edge Gateway — Pi 3B+ Setup ==="

# Kiểm tra Python version
PY=$(python3 --version 2>&1)
echo "Python: $PY"

# Cài các package thông thường (bỏ qua dòng tflite đã comment)
pip3 install flask==3.0.3 flask-cors==4.0.1 flask-apscheduler==1.13.1 pyserial==3.5 numpy==1.26.4

# Cài tflite-runtime từ wheel pre-built của Google Coral cho armv7l
PYVER=$(python3 -c "import sys; print(f'{sys.version_info.major}{sys.version_info.minor}')")
echo "Detecting Python version code: cp${PYVER}"

BASE="https://github.com/google-coral/pycoral/releases/download/v2.0.0"

if   [ "$PYVER" = "39" ];  then WHEEL="tflite_runtime-2.5.0.post1-cp39-cp39-linux_armv7l.whl"
elif [ "$PYVER" = "311" ]; then WHEEL="tflite_runtime-2.5.0.post1-cp311-cp311-linux_armv7l.whl"
elif [ "$PYVER" = "37" ];  then WHEEL="tflite_runtime-2.5.0.post1-cp37-cp37m-linux_armv7l.whl"
elif [ "$PYVER" = "38" ];  then WHEEL="tflite_runtime-2.5.0.post1-cp38-cp38-linux_armv7l.whl"
else
    echo "ERROR: Không có wheel cho Python cp${PYVER} / armv7l."
    echo "Xem: https://www.tensorflow.org/lite/guide/build_cmake_arm"
    exit 1
fi

pip3 install "${BASE}/${WHEEL}"

echo ""
echo "=== Cài đặt xong ==="
echo "Chạy gateway: cd src/edge_gateway && python3 app_main.py"
echo ""
echo "Override UART port nếu cần:"
echo "  UART_PORT=/dev/ttyAMA0 python3 app_main.py"
