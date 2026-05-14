"""
seed_db.py â€” Táº¡o dá»¯ liá»‡u giáº£ vÃ o SQLite Ä‘á»ƒ test Dashboard.

DÃ¹ng khi muá»‘n xem Dashboard mÃ  khÃ´ng cÃ³ ESP32 hay uart_thread cháº¡y.

Sá»­ dá»¥ng:
    python scripts/seed_db.py --db sensor_data.db --hours 2
"""
import argparse
import math
import random
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

CREATE_SQL = """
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


def generate_rows(hours: int, interval_s: int = 2) -> list:
    now = datetime.now(timezone.utc)
    start = now - timedelta(hours=hours)
    rows = []
    t = 0.0
    current = start
    while current <= now:
        temp  = 25.0 + 5.0 * math.sin(t / 300.0) + random.uniform(-0.3, 0.3)
        hum   = 60.0 + 10.0 * math.cos(t / 400.0) + random.uniform(-1.0, 1.0)
        co2   = int(450 + 200 * math.sin(t / 600.0) + random.uniform(-15, 15))
        light = int(2048 + 800 * math.sin(t / 150.0))
        fan   = min(100, max(0, int((temp - 24.0) * 15)))
        led   = 0

        rows.append((
            current.strftime("%Y-%m-%dT%H:%M:%S"),
            round(temp, 1), round(hum, 1),
            max(400, co2), max(0, light), fan, led
        ))
        current += timedelta(seconds=interval_s)
        t += interval_s

    return rows


def seed(db_path: str, hours: int) -> None:
    print(f"Generating {hours}h of fake data (2s interval)...")
    rows = generate_rows(hours)
    print(f"Inserting {len(rows)} rows into {db_path}...")

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.executescript(CREATE_SQL)
    conn.executemany(INSERT_SQL, rows)
    conn.commit()
    conn.close()
    print("Done.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed SQLite with fake sensor data")
    parser.add_argument("--db",    default="sensor_data.db", help="SQLite DB path")
    parser.add_argument("--hours", type=int, default=2, help="Hours of data to generate")
    args = parser.parse_args()
    seed(args.db, args.hours)
