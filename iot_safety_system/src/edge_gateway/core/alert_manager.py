"""
alert_manager.py — Khối thông báo cảnh báo.

Hỗ trợ 3 kênh:
  1. Web alert: ghi vào SQLite bảng alerts, Flask poll qua /api/alerts
  2. Telegram Bot: gửi tin nhắn qua Telegram API (cần internet)
     - Cấu hình: env TELEGRAM_TOKEN=xxx, TELEGRAM_CHAT_ID=xxx
  3. SMS qua SIM GSM (SIM800L): dùng AT commands qua serial port (fallback mất mạng)
     - Cấu hình: env GSM_PORT=/dev/ttyUSB0, ALERT_PHONE=+8490xxxx

Luồng thông báo:
  - Có mạng  → Web alert + Telegram
  - Mất mạng → Web alert + SMS qua SIM

Cooldown: 5 phút giữa các lần gửi alert cùng level để tránh spam.
"""
import logging
import os
import threading
import time
from typing import Optional

logger = logging.getLogger(__name__)

GSM_PORT      = os.environ.get("GSM_PORT", "")
ALERT_PHONE   = os.environ.get("ALERT_PHONE", "")
GSM_BAUD      = int(os.environ.get("GSM_BAUD", "9600"))

TELEGRAM_TOKEN   = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

COOLDOWN_S    = int(os.environ.get("ALERT_COOLDOWN_S", "300"))


class AlertManager:
    """
    Quản lý gửi cảnh báo: DB insert + Telegram + SMS GSM.
    Thread-safe — có thể gọi từ APScheduler hoặc CommandDispatcher.
    """

    def __init__(self, db_manager):
        self._db     = db_manager
        self._lock   = threading.Lock()
        self._last_alert: dict = {}

        self._gsm_available = False
        if GSM_PORT and ALERT_PHONE:
            self._init_gsm()
        else:
            logger.info("AlertManager: GSM not configured (set GSM_PORT + ALERT_PHONE to enable SMS)")

        self._telegram_available = bool(TELEGRAM_TOKEN and TELEGRAM_CHAT_ID)
        if self._telegram_available:
            logger.info("AlertManager: Telegram enabled (chat_id=%s)", TELEGRAM_CHAT_ID)
        else:
            logger.info("AlertManager: Telegram not configured (set TELEGRAM_TOKEN + TELEGRAM_CHAT_ID)")

    # ---------------------------------------------------------------- #
    # GSM Init                                                          #
    # ---------------------------------------------------------------- #

    def _init_gsm(self) -> None:
        try:
            import serial
            self._ser = serial.Serial(GSM_PORT, GSM_BAUD, timeout=2)
            self._ser.write(b"AT\r")
            time.sleep(0.5)
            resp = self._ser.read(self._ser.in_waiting or 64).decode("ascii", errors="ignore")
            if "OK" in resp:
                self._gsm_available = True
                logger.info("AlertManager: SIM800L ready on %s", GSM_PORT)
            else:
                logger.warning("AlertManager: SIM800L AT test failed — SMS disabled. Response: %r", resp)
                self._ser.close()
        except Exception as e:
            logger.warning("AlertManager: cannot open GSM port %s: %s — SMS disabled", GSM_PORT, e)

    # ---------------------------------------------------------------- #
    # Public API                                                        #
    # ---------------------------------------------------------------- #

    def check_and_fire(self, risk_score: float, data: dict,
                       level: str = "WARNING", message: str = "") -> None:
        with self._lock:
            now = time.monotonic()
            last = self._last_alert.get(level, 0.0)
            if now - last < COOLDOWN_S:
                remaining = int(COOLDOWN_S - (now - last))
                logger.debug("AlertManager: %s cooldown, %ds remaining", level, remaining)
                return

            self._last_alert[level] = now

        # Bắt buộc: ghi vào DB (web alert)
        self._db.insert_alert(level, message, risk_score)
        logger.warning("ALERT [%s] risk=%.3f: %s", level, risk_score, message)

        # Thử Telegram trước (cần internet)
        telegram_ok = False
        if self._telegram_available:
            telegram_ok = self._send_telegram(level, risk_score, data, message)

        # Nếu Telegram thất bại (mất mạng) → fallback SMS qua SIM
        if not telegram_ok and self._gsm_available and ALERT_PHONE:
            self._send_sms(level, risk_score, data, message)

    # ---------------------------------------------------------------- #
    # Telegram Bot                                                      #
    # ---------------------------------------------------------------- #

    def _send_telegram(self, level: str, risk_score: float,
                       data: dict, message: str) -> bool:
        """
        Gửi alert qua Telegram Bot API.
        Trả về True nếu thành công, False nếu thất bại (mất mạng).
        """
        try:
            import requests
        except ImportError:
            logger.debug("AlertManager: requests not installed, Telegram skipped")
            return False

        temp = data.get("temperature", "?")
        co2  = data.get("co2_ppm", "?")
        hum  = data.get("humidity", "?")
        emoji = "\U0001F534" if level == "DANGER" else "\U0001F7E0"

        text = (
            f"{emoji} *IoT Safety Alert* {emoji}\n"
            f"*Level:* {level}\n"
            f"*Risk:* {risk_score:.2f}\n"
            f"*Temp:* {temp}°C | *Humidity:* {hum}%\n"
            f"*CO2:* {co2} ppm\n"
            f"*Message:* {message}"
        )

        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        payload = {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": text,
            "parse_mode": "Markdown",
        }

        try:
            resp = requests.post(url, json=payload, timeout=5)
            if resp.status_code == 200:
                logger.info("AlertManager: Telegram sent (risk=%.2f)", risk_score)
                return True
            else:
                logger.warning("AlertManager: Telegram HTTP %d: %s", resp.status_code, resp.text)
                return False
        except Exception as e:
            logger.warning("AlertManager: Telegram failed (mất mạng?): %s", e)
            return False

    # ---------------------------------------------------------------- #
    # SMS via SIM800L AT commands (fallback khi mất mạng)               #
    # ---------------------------------------------------------------- #

    def _send_sms(self, level: str, risk_score: float,
                  data: dict, message: str) -> None:
        try:
            temp = data.get("temperature", "?")
            co2  = data.get("co2_ppm", "?")
            sms_body = (
                f"[{level}] IoT Safety Alert!\n"
                f"Risk: {risk_score:.2f}\n"
                f"Temp: {temp}C, CO2: {co2}ppm\n"
                f"{message}"
            )

            import serial
            ser = self._ser
            ser.reset_input_buffer()

            ser.write(b"AT+CMGF=1\r")
            time.sleep(0.3)
            ser.read(ser.in_waiting or 64)

            cmd = f'AT+CMGS="{ALERT_PHONE}"\r'
            ser.write(cmd.encode("ascii"))
            time.sleep(0.5)
            resp = ser.read(ser.in_waiting or 64).decode("ascii", errors="ignore")
            if ">" not in resp:
                logger.error("AlertManager: SMS prompt not received: %r", resp)
                return

            ser.write(sms_body.encode("ascii") + b"\x1a")
            time.sleep(4)
            resp = ser.read(ser.in_waiting or 128).decode("ascii", errors="ignore")

            if "+CMGS:" in resp:
                logger.info("AlertManager: SMS sent to %s (risk=%.2f)", ALERT_PHONE, risk_score)
            else:
                logger.error("AlertManager: SMS send failed: %r", resp)

        except Exception as e:
            logger.error("AlertManager: SMS exception: %s", e)
