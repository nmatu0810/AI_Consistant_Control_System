"""
simulate_stm32.py — Giả lập STM32F407 gửi UART frame liên tục.

Dùng để test Pi offline mà không cần phần cứng thật.
Gửi DATA frame mỗi 2 giây trên một virtual serial port.

Sử dụng:
    # Tạo cặp virtual port (cần socat trên Linux):
    socat -d -d pty,raw,echo=0 pty,raw,echo=0
    # → /dev/pts/3 ↔ /dev/pts/4
    # STM32 simulator dùng /dev/pts/3, Pi app dùng /dev/pts/4

    python simulate_stm32.py --port /dev/pts/3

    # Hoặc trên Windows (COM port giả):
    python simulate_stm32.py --port COM3
"""
import argparse
import math
import random
import sys
import time

import serial


def calc_xor(payload: str) -> str:
    xval = 0
    for c in payload:
        xval ^= ord(c)
    return f"{xval:02X}"


def build_data_frame(temp: float, hum: float, co2: int,
                     light: int, fan: int, led: int) -> str:
    payload = f"DATA:{temp:.1f}:{hum:.1f}:{co2}:{light}:{fan}:{led}"
    return f"{payload}*{calc_xor(payload)}\n"


def simulate(port: str, baud: int = 115200, interval: float = 2.0) -> None:
    print(f"[Simulator] Opening {port} @ {baud} baud, interval={interval}s")
    try:
        ser = serial.Serial(port, baud, timeout=1)
    except serial.SerialException as e:
        print(f"[Simulator] Cannot open port: {e}", file=sys.stderr)
        sys.exit(1)

    print("[Simulator] Running — Ctrl+C to stop")
    t = 0.0
    try:
        while True:
            # Giả lập dao động có chu kỳ + nhiễu ngẫu nhiên
            temp  = 25.0 + 5.0 * math.sin(t / 30.0) + random.uniform(-0.3, 0.3)
            hum   = 60.0 + 10.0 * math.cos(t / 45.0) + random.uniform(-1.0, 1.0)
            co2   = int(450 + 200 * math.sin(t / 60.0) + random.uniform(-10, 10))
            light = int(2048 + 1000 * math.sin(t / 20.0))
            fan   = min(100, max(0, int((temp - 24.0) * 20)))
            led   = 0

            frame = build_data_frame(
                round(temp, 1), round(hum, 1),
                co2, light, fan, led
            )
            ser.write(frame.encode("ascii"))
            print(f"[TX] {frame.strip()}")

            # Đọc CMD nếu có (non-blocking)
            if ser.in_waiting:
                raw = ser.readline().decode("ascii", errors="ignore").strip()
                if raw:
                    print(f"[RX] {raw}")
                    # Gửi ACK lại
                    parts = raw.split(":")
                    if len(parts) >= 3 and parts[0] == "CMD":
                        action = parts[1]
                        value  = parts[2].split("*")[0]
                        ack_payload = f"ACK:{action}:{value}"
                        ack = f"{ack_payload}*{calc_xor(ack_payload)}\n"
                        ser.write(ack.encode("ascii"))
                        print(f"[TX ACK] {ack.strip()}")

            t += interval
            time.sleep(interval)

    except KeyboardInterrupt:
        print("\n[Simulator] Stopped")
    finally:
        ser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="STM32 UART Simulator")
    parser.add_argument("--port",     default="/dev/pts/3", help="Serial port")
    parser.add_argument("--baud",     type=int, default=115200)
    parser.add_argument("--interval", type=float, default=2.0, help="Send interval (s)")
    args = parser.parse_args()
    simulate(args.port, args.baud, args.interval)
