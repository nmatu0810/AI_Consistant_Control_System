import serial
import serial.tools.list_ports
import time
import threading
import argparse
import sys

def checksum(payload: str) -> str:
    xval = 0
    for char in payload:
        xval ^= ord(char)
    return f"{xval:02X}"

def build_frame(cmd_input: str):
    """Tráº£ vá» (frame_str, error_str)"""
    parts = cmd_input.strip().split(":")
    if len(parts) != 2:
        return None, "CÃº phÃ¡p sai. Vui lÃ²ng gÃµ ACTION:VALUE (vd: SET_FAN:50)."
    payload = f"CMD:{cmd_input.strip()}"
    cs = checksum(payload)
    return f"{payload}*{cs}\n", None

_input_active = False  # True khi Ä‘ang chá» user gÃµ

def read_from_port(ser, ack_only=False):
    while True:
        try:
            line = ser.readline().decode('ascii', errors='ignore').strip()
            if not line:
                continue
            if ack_only and not line.startswith("ACK:"):
                continue
            # XÃ³a dÃ²ng >> Ä‘ang hiá»‡n, in ESP32 output, rá»“i in láº¡i >>
            if _input_active:
                sys.stdout.write(f"\r\033[K[ESP32]: {line}\n>> ")
                sys.stdout.flush()
            else:
                print(f"[ESP32]: {line}")
        except Exception as e:
            print(f"[Error reading]: {e}")
            break

def open_port(port_name: str):
    try:
        ser = serial.Serial(port_name, 115200, timeout=1)
        print(f"ÄÃ£ má»Ÿ {port_name} á»Ÿ baud 115200.")
        return ser
    except Exception as e:
        print(f"Lá»—i má»Ÿ cá»•ng: {e}")
        return None

def interactive_mode(ser):
    global _input_active
    print("\nCÃ¡c lá»‡nh cÃ³ sáºµn:")
    print("  PING:1              â€” kiá»ƒm tra káº¿t ná»‘i")
    print("  SET_FAN:<0-100>     â€” Ä‘áº·t tá»‘c Ä‘á»™ quáº¡t (vd: SET_FAN:80)")
    print("  SET_LED:<0/1>       â€” báº­t/táº¯t relay Ä‘Ã¨n")
    print("  SET_TEMP:<10-60>    â€” Ä‘áº·t nhiá»‡t Ä‘á»™ setpoint (vd: SET_TEMP:26.5)")
    print("GÃµ 'exit' Ä‘á»ƒ thoÃ¡t.\n")

    try:
        while True:
            _input_active = True
            cmd_input = input(">> ")
            _input_active = False
            if cmd_input.lower() == 'exit':
                break
            if not cmd_input.strip():
                continue
            frame, err = build_frame(cmd_input)
            if err:
                print(err)
                continue
            ser.write(frame.encode('ascii'))
            print(f"[Host Sent]: {frame.strip()}")
    except KeyboardInterrupt:
        pass

def oneshot_mode(ser, cmd_input: str, wait_ack=True):
    frame, err = build_frame(cmd_input)
    if err:
        print(err)
        return
    # Khá»Ÿi luá»“ng Ä‘á»c ACK
    ack_received = threading.Event()

    def wait_for_ack():
        deadline = time.time() + 1.5
        while time.time() < deadline:
            try:
                line = ser.readline().decode('ascii', errors='ignore').strip()
                if line:
                    print(f"[ESP32]: {line}")
                if line.startswith("ACK:"):
                    ack_received.set()
                    return
            except Exception:
                break

    t = threading.Thread(target=wait_for_ack, daemon=True)
    t.start()
    ser.write(frame.encode('ascii'))
    print(f"[Host Sent]: {frame.strip()}")
    t.join(timeout=1.5)
    if wait_ack and not ack_received.is_set():
        print("[Timeout] KhÃ´ng nháº­n Ä‘Æ°á»£c ACK tá»« ESP32.")

def main():
    parser = argparse.ArgumentParser(description="ESP32 UART Tester")
    parser.add_argument("--port", help="TÃªn cá»•ng COM (vd: COM4)")
    parser.add_argument("--cmd",  help="Gá»­i 1 lá»‡nh rá»“i thoÃ¡t (vd: SET_LED:1)")
    parser.add_argument("--ack-only", action="store_true",
                        help="Cháº¿ Ä‘á»™ tÆ°Æ¡ng tÃ¡c: chá»‰ hiá»ƒn thá»‹ ACK, áº©n DATA frames")
    args = parser.parse_args()

    # Chá»n port
    if args.port:
        port_name = args.port
    else:
        print("--- ESP32 UART SIMULATOR ---")
        ports = list(serial.tools.list_ports.comports())
        if not ports:
            print("KhÃ´ng tÃ¬m tháº¥y cá»•ng COM nÃ o!")
            return
        for i, p in enumerate(ports):
            print(f"[{i}] {p.device} - {p.description}")
        try:
            idx = int(input("Chá»n cá»•ng COM (sá»‘): "))
            port_name = ports[idx].device
        except (ValueError, IndexError):
            print("Lá»±a chá»n khÃ´ng há»£p lá»‡.")
            return

    ser = open_port(port_name)
    if ser is None:
        return

    try:
        if args.cmd:
            # One-shot: gá»­i lá»‡nh, chá» ACK, thoÃ¡t
            time.sleep(0.3)
            oneshot_mode(ser, args.cmd)
        else:
            # Interactive: luá»“ng Ä‘á»c ná»n + input loop
            t = threading.Thread(target=read_from_port,
                                 args=(ser, args.ack_only), daemon=True)
            t.start()
            time.sleep(0.5)
            interactive_mode(ser)
    finally:
        ser.close()
        print("ÄÃ£ Ä‘Ã³ng káº¿t ná»‘i.")

if __name__ == "__main__":
    main()
