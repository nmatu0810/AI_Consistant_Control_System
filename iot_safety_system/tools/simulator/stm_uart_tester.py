import serial
import serial.tools.list_ports
import time
import threading

def checksum(payload: str) -> str:
    xval = 0
    for char in payload:
        xval ^= ord(char)
    return f"{xval:02X}"

def read_from_port(ser):
    while True:
        try:
            line = ser.readline().decode('ascii', errors='ignore').strip()
            if line:
                print(f"[STM32]: {line}")
        except Exception as e:
            print(f"[Error reading]: {e}")
            break

def main():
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

    try:
        ser = serial.Serial(port_name, 115200, timeout=1)
        print(f"Đã mở {port_name} ở baud 115200.")
    except Exception as e:
        print(f"Lỗi mở cổng: {e}")
        return

    # Khởi động luồng đọc nền
    t = threading.Thread(target=read_from_port, args=(ser,), daemon=True)
    t.start()
    
    time.sleep(1) # Chờ MCU khởi động
    print("\nCác lệnh có sẵn: FAN:<duty (0-100)>, LIGHT:ON/OFF")
    print("Ví dụ: Gõ 'FAN:50' để chỉnh quạt 50%. Gõ 'exit' để thoát.\n")

    try:
        while True:
            cmd_input = input(">> ")
            if cmd_input.lower() == 'exit':
                break
            if cmd_input:
                # Bọc frame
                action_part = cmd_input.split(":")
                if len(action_part) != 2:
                    print("Cú pháp sai. Vui lòng gõ ACTION:VALUE (vd: FAN:50).")
                    continue
                
                payload = f"CMD:{cmd_input}"
                cs = checksum(payload)
                frame = f"{payload}*{cs}\n"
                ser.write(frame.encode('ascii'))
                print(f"[Host Sent]: {frame.strip()}")
                
    except KeyboardInterrupt:
        pass
    finally:
        ser.close()
        print("Đã đóng kết nối.")

if __name__ == "__main__":
    main()
