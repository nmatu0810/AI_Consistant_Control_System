"""
db_manager.py — SQLite WAL mode, ghi batch mỗi 60 giây.

Quy tắc bắt buộc:
- PRAGMA journal_mode=WAL — Flask đọc lịch sử không bị block.
- Cache dữ liệu vào list RAM, executemany mỗi 60s.
- Không ghi từng dòng (tránh bào mòn thẻ SD).
"""
import sqlite3
import threading
import time
import logging
from typing import List, Optional

logger = logging.getLogger(__name__)

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS sensor_readings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    temperature REAL,
    humidity    REAL,
    co2_ppm     INTEGER,
    light_raw   INTEGER,
    fan_duty    INTEGER,
    led_status  INTEGER
);
CREATE INDEX IF NOT EXISTS idx_ts ON sensor_readings (ts);
"""

INSERT_SQL = """
INSERT INTO sensor_readings
    (ts, temperature, humidity, co2_ppm, light_raw, fan_duty, led_status)
VALUES (?, ?, ?, ?, ?, ?, ?)
"""

CREATE_ALERTS_SQL = """
CREATE TABLE IF NOT EXISTS alerts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT NOT NULL,
    level      TEXT NOT NULL,
    message    TEXT,
    risk_score REAL
);
CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts (ts);
"""

INSERT_ALERT_SQL = """
INSERT INTO alerts (ts, level, message, risk_score)
VALUES (?, ?, ?, ?)
"""


class DBManager:
    FLUSH_INTERVAL_S = 60   # Ghi batch mỗi 60 giây
    MAX_CACHE_SIZE   = 200  # Flush sớm nếu cache quá lớn

    def __init__(self, db_path: str):
        self._db_path = db_path
        self._cache: List[tuple] = []
        self._lock  = threading.Lock()
        self._last_flush = time.monotonic()
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")  # Cân bằng giữa an toàn và tốc độ
        return conn

    def _init_db(self) -> None:
        try:
            with self._get_conn() as conn:
                conn.executescript(CREATE_TABLE_SQL)
                conn.executescript(CREATE_ALERTS_SQL)
            logger.info("DB initialized: %s (WAL mode)", self._db_path)
        except Exception as e:
            logger.error("DB init failed: %s", e)

    def cache_reading(self, data: dict) -> None:
        """
        Đẩy 1 bản đọc vào cache RAM.
        Flush ngay nếu cache quá lớn.
        """
        row = (
            data.get("timestamp", ""),
            data.get("temperature"),
            data.get("humidity"),
            data.get("co2_ppm"),
            data.get("light_raw"),
            data.get("fan_duty", 0),
            data.get("led_status", 0),
        )
        with self._lock:
            self._cache.append(row)
            should_flush = (
                len(self._cache) >= self.MAX_CACHE_SIZE
                or (time.monotonic() - self._last_flush) >= self.FLUSH_INTERVAL_S
            )

        if should_flush:
            self.flush()

    def flush(self) -> None:
        """Ghi toàn bộ cache vào SQLite bằng executemany."""
        with self._lock:
            if not self._cache:
                return
            batch = self._cache[:]
            self._cache.clear()
            self._last_flush = time.monotonic()

        try:
            with self._get_conn() as conn:
                conn.executemany(INSERT_SQL, batch)
            logger.debug("DB flush: %d rows written", len(batch))
        except Exception as e:
            logger.error("DB flush failed: %s", e)
            # Đưa lại vào cache nếu ghi thất bại
            with self._lock:
                self._cache = batch + self._cache

    def query_history(self, minutes: int = 60, limit: int = 500) -> List[dict]:
        """
        Trả về list dữ liệu lịch sử trong X phút gần nhất.
        Flask gọi hàm này từ GET /api/history.
        WAL mode đảm bảo không block luồng ghi.
        """
        minutes = min(max(minutes, 1), 1440)
        limit   = min(max(limit, 1), 2000)

        sql = """
        SELECT ts, temperature, humidity, co2_ppm, light_raw, fan_duty
        FROM sensor_readings
        WHERE ts >= datetime('now', ?, 'localtime')
        ORDER BY ts ASC
        LIMIT ?
        """
        interval_str = f"-{minutes} minutes"
        try:
            conn = self._get_conn()
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(sql, (interval_str, limit))
            rows = [dict(r) for r in cursor.fetchall()]
            conn.close()
            return rows
        except Exception as e:
            logger.error("DB query failed: %s", e)
            return []

    def get_db_size_mb(self) -> float:
        import os
        try:
            return os.path.getsize(self._db_path) / (1024 * 1024)
        except OSError:
            return 0.0

    def insert_alert(self, level: str, message: str, risk_score: float) -> None:
        """
        Ghi alert vào bảng alerts ngay lập tức (không cache).
        Được gọi từ AlertManager — alert cần lưu ngay, không delay 60s.
        """
        from datetime import datetime, timezone
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
        try:
            with self._get_conn() as conn:
                conn.execute(INSERT_ALERT_SQL, (ts, level, message, risk_score))
            logger.debug("Alert saved: [%s] %s (risk=%.3f)", level, message, risk_score)
        except Exception as e:
            logger.error("DB insert_alert failed: %s", e)

    def query_alerts(self, limit: int = 20) -> list:
        """Trả về danh sách alerts gần nhất. Flask gọi từ GET /api/alerts."""
        limit = min(max(limit, 1), 100)
        sql = """
        SELECT ts, level, message, risk_score
        FROM alerts
        ORDER BY ts DESC
        LIMIT ?
        """
        try:
            conn = self._get_conn()
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(sql, (limit,))
            rows = [dict(r) for r in cursor.fetchall()]
            conn.close()
            return rows
        except Exception as e:
            logger.error("DB query_alerts failed: %s", e)
            return []
