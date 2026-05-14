import os
import pandas as pd
import numpy as np

# Đường dẫn
BASE_DIR = os.path.dirname(os.path.dirname(__file__))
INPUT_FILE = os.path.join(BASE_DIR, "data", "processed", "sensor_data.csv")
OUTPUT_FILE = os.path.join(BASE_DIR, "data", "processed", "sensor_data_augmented.csv")



def inject_event(df, start_idx, target_temp, target_co2, duration_steps):
    """Tiêm 1 sự cố vào dataframe tại vị trí start_idx."""
    end_idx = min(start_idx + duration_steps, len(df) - 1)
    actual_steps = end_idx - start_idx

    base_temp = df.at[start_idx, 'temperature']
    base_co2  = df.at[start_idx, 'co2_ppm']

    temp_trend = np.linspace(base_temp, target_temp, actual_steps)
    co2_trend  = np.linspace(base_co2,  target_co2,  actual_steps)

    temp_noise = np.random.normal(0, 0.4, actual_steps)
    co2_noise  = np.random.normal(0, 8.0, actual_steps)

    df.loc[start_idx:end_idx-1, 'temperature'] = np.clip(temp_trend + temp_noise, 15.0, 85.0)
    df.loc[start_idx:end_idx-1, 'co2_ppm']     = np.clip(co2_trend  + co2_noise,  400.0, 8192.0)


def augment_data():
    print(f"Loading data from {INPUT_FILE}...")
    df = pd.read_csv(INPUT_FILE)
    total_rows = len(df)
    print(f"Original shape: {df.shape}")

    np.random.seed(42)

    # ------------------------------------------------------------------ #
    # Loại 1 — WARNING ONLY (200 sự cố)
    #   CO2: 850–1400 ppm | Temp: 28.5–31.5°C
    #   Duration: 45 phút (1350 steps × 2s)
    #   Mục đích: model học ranh giới Normal/Warning
    # ------------------------------------------------------------------ #
    N_WARNING = 200
    starts_warn = np.random.choice(
        np.arange(0, total_rows - 1350), size=N_WARNING, replace=False
    )
    for s in starts_warn:
        inject_event(
            df, s,
            target_temp = np.random.uniform(28.5, 31.5),
            target_co2  = np.random.uniform(850.0, 1400.0),
            duration_steps = 1350
        )
    print(f"[1/4] Injected {N_WARNING} Warning-only events (45 min each)")

    # ------------------------------------------------------------------ #
    # Loại 2 — GRADUAL WARNING → DANGER (350 sự cố — tăng từ 150)
    #   Giai đoạn 1 (30 phút): leo dần vào Warning
    #   Giai đoạn 2 (30 phút): leo tiếp vào Danger
    #   Mục đích: model học chuỗi thời gian leo thang
    # ------------------------------------------------------------------ #
    N_GRADUAL = 350
    starts_grad = np.random.choice(
        np.arange(0, total_rows - 1800), size=N_GRADUAL, replace=False
    )
    for s in starts_grad:
        # Phase 1 → Warning
        inject_event(
            df, s,
            target_temp = np.random.uniform(29.0, 31.5),
            target_co2  = np.random.uniform(900.0, 1400.0),
            duration_steps = 900
        )
        # Phase 2 → Danger (bắt đầu ngay sau Phase 1)
        inject_event(
            df, s + 900,
            target_temp = np.random.uniform(35.0, 45.0),
            target_co2  = np.random.uniform(2000.0, 4000.0),
            duration_steps = 900
        )
    print(f"[2/4] Injected {N_GRADUAL} gradual Warning->Danger events (60 min each)")

    # ------------------------------------------------------------------ #
    # Loại 3 — SUDDEN DANGER SPIKE (250 sự cố — tăng từ 100)
    #   CO2 và Temp tăng đột ngột trong 15 phút
    #   Mô phỏng: cháy, rò rỉ đột ngột
    # ------------------------------------------------------------------ #
    N_SPIKE = 250
    starts_spike = np.random.choice(
        np.arange(0, total_rows - 450), size=N_SPIKE, replace=False
    )
    for s in starts_spike:
        inject_event(
            df, s,
            target_temp = np.random.uniform(38.0, 55.0),
            target_co2  = np.random.uniform(3000.0, 6000.0),
            duration_steps = 450
        )
    print(f"[3/4] Injected {N_SPIKE} sudden Danger spike events (15 min each)")

    # ------------------------------------------------------------------ #
    # Loại 4 — SUSTAINED DANGER (200 sự cố — MỚI)
    #   Danger kéo dài liên tục 60-90 phút để model học trạng thái bền
    #   Mô phỏng: phòng đóng kín lâu, nhiệt độ cao ban ngày
    # ------------------------------------------------------------------ #
    N_SUSTAINED = 200
    starts_sustained = np.random.choice(
        np.arange(0, total_rows - 2700), size=N_SUSTAINED, replace=False
    )
    for s in starts_sustained:
        inject_event(
            df, s,
            target_temp = np.random.uniform(34.0, 42.0),
            target_co2  = np.random.uniform(1700.0, 3500.0),
            duration_steps = np.random.randint(1800, 2700)  # 60–90 phút
        )
    print(f"[4/4] Injected {N_SUSTAINED} sustained Danger events (60-90 min each)")

    # Thống kê lại
    danger_temp = (df['temperature'] > 33).sum()
    danger_co2  = (df['co2_ppm'] > 1600).sum()
    warn_temp   = ((df['temperature'] > 27) & (df['temperature'] <= 33)).sum()
    warn_co2    = ((df['co2_ppm'] > 700) & (df['co2_ppm'] <= 1600)).sum()
    total = len(df)
    print(f"\nStats after augmentation (total={total}):")
    print(f" - Danger  (Temp>33°C  OR CO2>1600ppm): Temp={danger_temp} | CO2={danger_co2}")
    print(f" - Warning (Temp 27-33 OR CO2 700-1600): Temp={warn_temp}  | CO2={warn_co2}")
    print(f" - Danger CO2 ratio: {danger_co2/total*100:.1f}% (target: ≥10%)")

    print(f"\nSaving augmented data to {OUTPUT_FILE}...")
    df.to_csv(OUTPUT_FILE, index=False)
    print("Done!")

if __name__ == "__main__":
    augment_data()
