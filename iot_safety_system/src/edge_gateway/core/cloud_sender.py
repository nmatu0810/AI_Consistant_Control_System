"""
cloud_sender.py — Gửi time-series data lên Cloud Server.

Sơ đồ: Pi → HTTP POST → Cloud Server (Training & Update)

Cấu hình (biến môi trường, optional):
  CLOUD_ENDPOINT: URL endpoint nhận data (vd: https://myserver.com/api/ingest)
  DEVICE_ID:      Tên định danh thiết bị (mặc định: iot-pi-001)
  CLOUD_BATCH_SIZE: Số records gửi mỗi batch (mặc định: 50)

Nếu CLOUD_ENDPOINT không được cấu hình → chỉ log INFO, không crash.
Retry 3 lần nếu HTTP error, sau đó drop batch và log WARNING.
"""
import logging
import os
import threading
import time
from typing import Optional
from collections import deque

logger = logging.getLogger(__name__)

CLOUD_ENDPOINT  = os.environ.get("CLOUD_ENDPOINT", "")
DEVICE_ID       = os.environ.get("DEVICE_ID", "iot-pi-001")
CLOUD_BATCH_SIZE = int(os.environ.get("CLOUD_BATCH_SIZE", "50"))
FLUSH_INTERVAL_S = int(os.environ.get("CLOUD_FLUSH_INTERVAL_S", "30"))
MAX_BUFFER       = 1000  # Records tối đa buffer local
MAX_RETRIES      = 3


class CloudSender:
    """
    Buffer dữ liệu sensor và gửi batch lên Cloud endpoint mỗi 30 giây.
    Thread-safe — được gọi từ APScheduler hoặc uart_thread.
    """

    def __init__(self):
        self._buffer: deque = deque(maxlen=MAX_BUFFER)
        self._lock   = threading.Lock()
        self._enabled = bool(CLOUD_ENDPOINT)

        if self._enabled:
            logger.info("CloudSender: enabled → %s (device=%s)", CLOUD_ENDPOINT, DEVICE_ID)
        else:
            logger.info(
                "CloudSender: disabled (set CLOUD_ENDPOINT env var to enable). "
                "Data will only be stored locally in SQLite."
            )

    def enqueue(self, data: dict, risk_score: Optional[float] = None) -> None:
        """
        Đưa 1 bản đọc vào buffer local.
        Gọi từ uart_thread sau khi parse DATA frame thành công.
        """
        if not self._enabled:
            return

        record = {
            "device_id":   DEVICE_ID,
            "timestamp":   data.get("timestamp"),
            "temperature": data.get("temperature"),
            "humidity":    data.get("humidity"),
            "co2_ppm":     data.get("co2_ppm"),
            "light_raw":   data.get("light_raw"),
            "risk_score":  risk_score,
        }
        with self._lock:
            self._buffer.append(record)

    def flush(self) -> None:
        """
        Gửi batch từ buffer lên Cloud endpoint.
        Gọi định kỳ từ APScheduler mỗi FLUSH_INTERVAL_S giây.
        """
        if not self._enabled:
            return

        with self._lock:
            if not self._buffer:
                return
            batch = list(self._buffer)[:CLOUD_BATCH_SIZE]
            # Xóa đúng số lượng đã lấy
            for _ in range(len(batch)):
                if self._buffer:
                    self._buffer.popleft()

        self._send_batch(batch)

    def _send_batch(self, batch: list) -> None:
        """Gửi batch qua HTTP POST với retry."""
        try:
            import requests  # lazy import — tránh crash nếu requests chưa cài
        except ImportError:
            logger.error("CloudSender: 'requests' not installed. Run: pip install requests")
            return

        payload = {
            "device_id": DEVICE_ID,
            "count":     len(batch),
            "records":   batch,
        }

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                resp = requests.post(
                    CLOUD_ENDPOINT,
                    json=payload,
                    timeout=10,
                    headers={"Content-Type": "application/json"},
                )
                if resp.status_code in (200, 201, 204):
                    logger.info(
                        "CloudSender: sent %d records (attempt %d, status %d)",
                        len(batch), attempt, resp.status_code
                    )
                    return
                else:
                    logger.warning(
                        "CloudSender: HTTP %d on attempt %d/%d",
                        resp.status_code, attempt, MAX_RETRIES
                    )
            except requests.exceptions.RequestException as e:
                logger.warning("CloudSender: request error attempt %d/%d: %s",
                               attempt, MAX_RETRIES, e)

            if attempt < MAX_RETRIES:
                time.sleep(2 ** attempt)  # Exponential backoff: 2s, 4s

        logger.warning("CloudSender: dropped batch of %d records after %d retries",
                       len(batch), MAX_RETRIES)
