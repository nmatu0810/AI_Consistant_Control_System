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
    """Trả về (frame_str, error_str)"""
    parts = cmd_input.strip().split(":")
    if len(parts) != 2:
        return None, "Cú pháp sai. Vui lòng gõ ACTION:VALUE (vd: SET_FAN:50)."
    payload = f"CMD:{cmd_input.strip()}"
    cs = checksum(payload)
    return f"{payload}*{cs}\n", None

_input_active = False  # True khi đang chờ user gõ

def read_from_port(ser, ack_only=False):
    while True:
        try:
            line = ser.readline().decode('ascii', errors='ignore').strip()
            if not line:
                continue
            if ack_only and not line.startswith("ACK:"):
                continue
            # Xóa dòng >> đang hiện, in STM32 output, rồi in lại >>
            if _input_active:
                sys.stdout.write(f"\r\033[K[STM32]: {line}\n>> ")
                sys.stdout.flush()
            else:
                print(f"[STM32]: {line}")
        except Exception as e:
            print(f"[Error reading]: {e}")
            break

def open_port(port_name: str):
    try:
        ser = serial.Serial(port_name, 115200, timeout=1)
        print(f"Đã mở {port_name} ở baud 115200.")
        return ser
    except Exception as e:
        print(f"Lỗi mở cổng: {e}")
        return None

def interactive_mode(ser):
    global _input_active
    print("\nCác lệnh có sẵn:")
    print("  PING:1              — kiểm tra kết nối")
    print("  SET_FAN:<0-100>     — đặt tốc độ quạt (vd: SET_FAN:80)")
    print("  SET_LED:<0/1>       — bật/tắt relay đèn")
    print("  SET_TEMP:<10-60>    — đặt nhiệt độ setpoint (vd: SET_TEMP:26.5)")
    print("Gõ 'exit' để thoát.\n")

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
    # Khởi luồng đọc ACK
    ack_received = threading.Event()

    def wait_for_ack():
        deadline = time.time() + 1.5
        while time.time() < deadline:
            try:
                line = ser.readline().decode('ascii', errors='ignore').strip()
                if line:
                    print(f"[STM32]: {line}")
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
        print("[Timeout] Không nhận được ACK từ STM32.")

def main():
    parser = argparse.ArgumentParser(description="STM32 UART Tester")
    parser.add_argument("--port", help="Tên cổng COM (vd: COM4)")
    parser.add_argument("--cmd",  help="Gửi 1 lệnh rồi thoát (vd: SET_LED:1)")
    parser.add_argument("--ack-only", action="store_true",
                        help="Chế độ tương tác: chỉ hiển thị ACK, ẩn DATA frames")
    args = parser.parse_args()

    # Chọn port
    if args.port:
        port_name = args.port
    else:
        print("--- STM32 UART SIMULATOR ---")
        ports = list(serial.tools.list_ports.comports())
        if not ports:
            print("Không tìm thấy cổng COM nào!")
            return
        for i, p in enumerate(ports):
            print(f"[{i}] {p.device} - {p.description}")
        try:
            idx = int(input("Chọn cổng COM (số): "))
            port_name = ports[idx].device
        except (ValueError, IndexError):
            print("Lựa chọn không hợp lệ.")
            return

    ser = open_port(port_name)
    if ser is None:
        return

    try:
        if args.cmd:
            # One-shot: gửi lệnh, chờ ACK, thoát
            time.sleep(0.3)
            oneshot_mode(ser, args.cmd)
        else:
            # Interactive: luồng đọc nền + input loop
            t = threading.Thread(target=read_from_port,
                                 args=(ser, args.ack_only), daemon=True)
            t.start()
            time.sleep(0.5)
            interactive_mode(ser)
    finally:
        ser.close()
        print("Đã đóng kết nối.")

if __name__ == "__main__":
    main()
