import os
import sys
import json
import csv
import glob
from datetime import datetime

# Đường dẫn
RAW_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "raw")
OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "processed")
OUT_FILE = os.path.join(OUT_DIR, "sensor_data.csv")

os.makedirs(OUT_DIR, exist_ok=True)

EXPECTED_COLS = ["timestamp", "temperature", "humidity", "co2_ppm", "light_raw"]

def safe_float(val, fallback=None):
    try:
        if val is None:
            return fallback
        return float(val)
    except:
        return fallback

def parse_iso_to_str(iso_time):
    # '2024-12-01T00:00:00.07309603Z' -> '2024-12-01 00:00:00'
    try:
        t = iso_time.replace("T", " ").split(".")[0]
        if t.endswith("Z"):
            t = t[:-1]
        return t
    except:
        return ""

def process_influx_json(filepath, csv_writer, line_limit=None):
    print(f"[{datetime.now().time()}] Processing JSON: {os.path.basename(filepath)}")
    count = 0
    with open(filepath, 'r', encoding='utf-8') as f:
        try:
            data = json.load(f)
            cols = data.get('columns', [])
            try:
                t_idx = cols.index('time')
                temp_idx = cols.index('temperature')
                hum_idx = cols.index('humidity')
                
                # Check for alternative naming if CO2_ppm doesn't exist
                if 'CO2_ppm' in cols:
                    co2_idx = cols.index('CO2_ppm')
                else:
                    return 0 # Chỉ nhận dataset xịn, bỏ dataset rác
                    
                # Có thể tìm chỉ số ánh sáng (light_raw) qua cường độ rò rỉ hoặc AirQ gì đó. 
                # Nếu trong InfluxDB không có light_raw thì ta mới tạm giả định, tuy LSTM trong Phase 4 cũng chẳng xài light_raw.
            except ValueError:
                print(f"  -> Missing required core columns.")
                return 0
                
            # State tracking cho Forward Fill
            last_temp, last_hum, last_co2 = None, None, None
            
            values = data.get('values', [])
            for row in values:
                t_str = parse_iso_to_str(row[t_idx])
                
                # Cập nhật State nếu có dữ liệu mới
                if row[temp_idx] is not None: last_temp = safe_float(row[temp_idx])
                if row[hum_idx] is not None:  last_hum = safe_float(row[hum_idx])
                if row[co2_idx] is not None:  last_co2 = safe_float(row[co2_idx])
                
                # Nếu chưa thu thập đủ cả 3 thông số thì khoan vội ghi
                if last_temp is None or last_hum is None or last_co2 is None:
                    continue
                    
                light = 2000.0 # light_raw mock
                
                # Lọc nhiễu
                if last_temp < 15.0 or last_temp > 50.0: continue
                if last_hum < 10.0 or last_hum > 100.0: continue
                if last_co2 < 400.0 or last_co2 > 5000.0: continue
                
                # Chỉ xuất ra file nếu thoả mãn mọi filter, gộp dữ liệu time khớp nhất
                csv_writer.writerow([t_str, last_temp, last_hum, last_co2, light])
                count += 1
                if line_limit and count >= line_limit:
                    break
        except Exception as e:
            print(f"  -> Error parsing JSON: {e}")
            
    return count

def main():
    print("Starting data merge and CLEANING preprocessing...")
    total_written = 0
    
    with open(OUT_FILE, 'w', newline='', encoding='utf-8') as out_f:
        writer = csv.writer(out_f)
        writer.writerow(EXPECTED_COLS)

        json_files = glob.glob(os.path.join(RAW_DIR, "*.json"))
        # SORT TỪ CŨ NHẤT -> MỚI NHẤT ĐỂ GIẢM LỆCH CHUỖI THỜI GIAN
        json_files.sort()
        
        # Chỉ tập trung bóc và làm sạch dữ liệu từ chuỗi chu kỳ của InfluxDB thật (Bỏ qua 2 file mixup lộn xộn kia)
        # Tăng Limit nếu muốn học nhiều hơn vì bây giờ Filter làm rụng rất nhiều cỏ dại
        MAX_PER_FILE = 200000 
        
        for j_file in json_files:
            wrote = process_influx_json(j_file, writer, line_limit=MAX_PER_FILE)
            total_written += wrote

    print(f"\n=> Done! EXTRACTED {total_written} CLEAN ROWS to {OUT_FILE}")

if __name__ == "__main__":
    main()
