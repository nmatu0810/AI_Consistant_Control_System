"""
uart_thread.py — Thread daemon duy nhất sở hữu cổng serial.

Quy tắc bắt buộc:
- 1 thread duy nhất đọc VÀ ghi serial → không có race condition.
- Đọc với timeout nhỏ (0.1s), giữa các lần đọc kiểm tra command_queue.
- Retry sau 5s khi SerialException — không crash process.
- Chờ ACK 2s sau khi gửi CMD, retry 1 lần nếu không nhận được.
"""
import logging
import queue
import re
import threading
import time
from datetime import datetime, timezone
from typing import Optional

import serial

from .state_manager import StateManager
from .db_manager import DBManager

logger = logging.getLogger(__name__)

# Regex parse DATA frame
DATA_PATTERN = re.compile(
    r"^DATA:([-\d.]+):([\d.]+):(\d+):(\d+):(\d+):(\d+):(\d+):(\d+)\*([0-9A-Fa-f]{2})$"
)
# Regex parse ACK frame
ACK_PATTERN = re.compile(
    r"^ACK:(\w+):([\w.]+)\*([0-9A-Fa-f]{2})$"
)


def _verify_xor(frame: str) -> bool:
    """Tính XOR từ đầu đến trước '*', so với 2 ký tự hex sau '*'."""
    star_idx = frame.rfind("*")
    if star_idx < 0 or star_idx + 2 >= len(frame):
        return False
    payload  = frame[:star_idx]
    try:
        expected = int(frame[star_idx + 1: star_idx + 3], 16)
    except ValueError:
        return False
    calculated = 0
    for c in payload:
        calculated ^= ord(c)
    return calculated == expected


class UartThread(threading.Thread):
    RETRY_DELAY_S  = 5.0
    ACK_TIMEOUT_S  = 2.0
    MAX_ACK_RETRY  = 1

    def __init__(self, port: str, baud: int,
                 state: StateManager,
                 cmd_queue: queue.Queue,
                 db: DBManager,
                 cloud_sender=None):
        super().__init__(daemon=True, name="UartThread")
        self._port         = port
        self._baud         = baud
        self._state        = state
        self._cmd_queue    = cmd_queue
        self._db           = db
        self._cloud        = cloud_sender   # Optional CloudSender
        self._ser: Optional[serial.Serial] = None

        # ACK synchronization
        self._ack_event  = threading.Event()
        self._ack_action: Optional[str] = None

    # ---------------------------------------------------------------- #
    # Main loop                                                         #
    # ---------------------------------------------------------------- #

    def run(self) -> None:
        while True:
            try:
                self._connect_and_loop()
            except Exception as e:
                logger.error("UART thread fatal error: %s — retry in %ds", e, self.RETRY_DELAY_S)
                time.sleep(self.RETRY_DELAY_S)

    def _connect_and_loop(self) -> None:
        logger.info("Opening serial port %s @ %d baud", self._port, self._baud)
        self._ser = serial.Serial(
            port=self._port,
            baudrate=self._baud,
            timeout=0.1,        # Non-blocking read với timeout nhỏ
        )
        logger.info("Serial port opened")

        while True:
            # --- RX: đọc 1 dòng ---
            try:
                raw = self._ser.readline()
            except serial.SerialException as e:
                logger.warning("Serial read error: %s — reconnecting", e)
                self._ser.close()
                time.sleep(self.RETRY_DELAY_S)
                return  # Thoát → vòng ngoài reconnect

            if raw:
                line = raw.decode("ascii", errors="ignore").strip()
                self._process_frame(line)

            # --- TX: gửi lệnh đang chờ trong queue ---
            self._flush_cmd_queue()

    def _process_frame(self, line: str) -> None:
        if not line:
            return

        # DATA frame
        m = DATA_PATTERN.match(line)
        if m:
            if not _verify_xor(line):
                logger.debug("DATA checksum fail, dropped: %s", line)
                return
            data = {
                "timestamp":   datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
                "temperature": float(m.group(1)),
                "humidity":    float(m.group(2)),
                "co2_ppm":     int(m.group(3)),
                "light_raw":   int(m.group(4)),
                "fan_duty":    int(m.group(5)),
                "led_status":  int(m.group(6)),
                "buzzer_status": int(m.group(7)),
                "mist_led_status": int(m.group(8)),
            }
            self._state.update_sensor_data(data)
            self._db.cache_reading(data)
            # Enqueue lên cloud nếu có CloudSender
            if self._cloud:
                self._cloud.enqueue(data)
            return

        # ACK frame
        m = ACK_PATTERN.match(line)
        if m:
            if _verify_xor(line):
                action = m.group(1)
                if self._ack_action == action:
                    self._ack_event.set()
            return

        logger.debug("Unknown frame: %s", line)

    def _flush_cmd_queue(self) -> None:
        """Gửi tất cả CMD đang trong queue, chờ ACK từng cái."""
        while True:
            try:
                frame = self._cmd_queue.get_nowait()
            except queue.Empty:
                break

            # Parse action từ frame để match ACK
            parts = frame.split(":")
            action = parts[1] if len(parts) >= 2 else ""
            self._send_with_ack(frame, action)
            self._cmd_queue.task_done()

    def _send_with_ack(self, frame: str, action: str) -> bool:
        """Gửi 1 CMD, chờ ACK. Retry 1 lần nếu không nhận được."""
        for attempt in range(self.MAX_ACK_RETRY + 1):
            self._ack_action = action
            self._ack_event.clear()

            try:
                self._ser.write(frame.encode("ascii"))
                self._ser.flush()
            except serial.SerialException as e:
                logger.error("Serial write error: %s", e)
                return False

            # Chờ ACK trong background: đọc tiếp trong 2s
            deadline = time.monotonic() + self.ACK_TIMEOUT_S
            while time.monotonic() < deadline:
                raw = self._ser.readline()
                if raw:
                    line = raw.decode("ascii", errors="ignore").strip()
                    self._process_frame(line)
                if self._ack_event.is_set():
                    logger.debug("ACK received for %s (attempt %d)", action, attempt + 1)
                    self._ack_action = None
                    return True

            logger.warning("ACK timeout for %s (attempt %d/%d)", action, attempt + 1, self.MAX_ACK_RETRY + 1)

        logger.warning("CMD_NO_ACK: %s — giving up", action)
        self._ack_action = None
        return False

    # ---------------------------------------------------------------- #
    # Public: gửi CMD từ Flask (đẩy vào queue, thread tự xử lý)       #
    # ---------------------------------------------------------------- #

    def enqueue_cmd(self, frame: str) -> None:
        """Flask/CommandDispatcher gọi hàm này. Không ghi serial trực tiếp."""
        self._cmd_queue.put(frame)
