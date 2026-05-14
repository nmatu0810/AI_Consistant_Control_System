# Hướng dẫn Kết nối Cloud (Cloud Setup Guide)

## Tổng quan

Hệ thống hỗ trợ gửi time-series data lên Cloud Server theo sơ đồ thiết kế. Kết nối cloud là **optional** — nếu không cấu hình thì hệ thống vẫn chạy hoàn toàn offline với SQLite local.

## Cấu hình nhanh (biến môi trường)

```bash
# Thêm vào file /etc/environment hoặc scripts/start_pi.sh
export CLOUD_ENDPOINT="https://your-server.com/api/ingest"
export DEVICE_ID="iot-pi-001"
export CLOUD_BATCH_SIZE=50
export CLOUD_FLUSH_INTERVAL_S=30
```

---

## Option 1: Test nhanh với ngrok (không cần VPS)

**Bước 1:** Cài ngrok trên máy tính cá nhân (Windows/Linux):
```bash
# Windows
winget install ngrok
# Linux
snap install ngrok
```

**Bước 2:** Chạy một Flask receiver đơn giản trên máy tính:
```python
# cloud_receiver.py — chạy trên máy tính cá nhân
from flask import Flask, request, jsonify
import json, datetime

app = Flask(__name__)

@app.route("/api/ingest", methods=["POST"])
def ingest():
    data = request.get_json()
    print(f"[{datetime.datetime.now()}] Received {data['count']} records from {data['device_id']}")
    # Lưu vào file JSON để xem
    with open("cloud_data.jsonl", "a") as f:
        f.write(json.dumps(data) + "\n")
    return jsonify({"status": "ok", "received": data["count"]}), 200

if __name__ == "__main__":
    app.run(port=8080)
```

**Bước 3:** Expose qua ngrok:
```bash
ngrok http 8080
# Ngrok sẽ tạo URL kiểu: https://abc123.ngrok-free.app
```

**Bước 4:** Set env trên Raspberry Pi:
```bash
export CLOUD_ENDPOINT="https://abc123.ngrok-free.app/api/ingest"
```

---

## Option 2: Deploy lên VPS

**Yêu cầu:** VPS bất kỳ (Ubuntu 20.04+), Python 3.8+

```bash
# Trên VPS
pip install flask gunicorn
# Chạy receiver
gunicorn -b 0.0.0.0:8080 cloud_receiver:app
# Mở firewall port 8080
ufw allow 8080
```

Set env:
```bash
export CLOUD_ENDPOINT="http://your-vps-ip:8080/api/ingest"
```

---

## Payload Format

CloudSender gửi HTTP POST với JSON:

```json
{
  "device_id": "iot-pi-001",
  "count": 50,
  "records": [
    {
      "device_id": "iot-pi-001",
      "timestamp": "2026-05-11T03:00:00",
      "temperature": 28.5,
      "humidity": 65.2,
      "co2_ppm": 850,
      "light_raw": 2048,
      "battery_pct": 95,
      "risk_score": 0.35
    }
    // ... 49 records khác
  ]
}
```

---

## Kiểm tra hoạt động

```bash
# Kiểm tra CloudSender log trên Pi
tail -f /var/log/iot_gateway.log | grep CloudSender

# Kiểm tra bằng curl thủ công
curl -X POST http://your-server/api/ingest \
  -H "Content-Type: application/json" \
  -d '{"device_id":"test","count":1,"records":[]}'
```

---

> **Lưu ý:** Nếu `CLOUD_ENDPOINT` không được set, CloudSender tự động disable và chỉ log INFO. Không cần thay đổi code.
