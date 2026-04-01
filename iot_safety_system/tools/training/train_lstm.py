"""
train_lstm.py — Huấn luyện LSTM dự đoán nhiệt độ và CO2 sau 10 phút.

Dữ liệu vào: CSV từ SQLite export hoặc seed_db.py
Mô hình output: model.h5 (Keras) → đưa vào export_tflite.py

Input shape:  [batch, 10, 4]  — (temp, hum, co2, light) × 10 bước
Output shape: [batch, 2]      — (predicted_temp, predicted_co2)

Sử dụng:
    python tools/training/train_lstm.py --data tools/training/data/sensor_data.csv
    python tools/training/train_lstm.py --data tools/training/data/sensor_data.csv --epochs 50
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")   # Không cần display
import matplotlib.pyplot as plt

# ===== Constants =====
N_WINDOW    = 10     # Số bước thời gian input
N_FEATURES  = 4      # [temperature, humidity, co2_ppm, light_raw]
N_OUTPUTS   = 2      # [temperature, co2_ppm] tại t+HORIZON
HORIZON     = 300    # Dự đoán 300 bước = 300×2s = 10 phút
BATCH_SIZE  = 64
DEFAULT_EPOCHS = 30

# Min-max normalization ranges (khớp với sliding_window.py trong gateway)
FEATURE_RANGES = {
    "temperature": (-40.0, 85.0),
    "humidity":    (0.0,   100.0),
    "co2_ppm":     (400.0, 8192.0),
    "light_raw":   (0.0,   4095.0),
}


# ===== Data loading & preprocessing =====

def load_csv(path: str) -> pd.DataFrame:
    """Đọc CSV — hỗ trợ cả format SQLite export ('ts') và seed_db ('ts')."""
    df = pd.read_csv(path)
    # Đổi tên cột 'ts' → 'timestamp' nếu cần
    if "ts" in df.columns and "timestamp" not in df.columns:
        df = df.rename(columns={"ts": "timestamp"})
    required = ["timestamp", "temperature", "humidity", "co2_ppm", "light_raw"]
    for col in required:
        if col not in df.columns:
            raise ValueError(f"CSV thiếu cột: {col}")
    df = df[required].dropna().reset_index(drop=True)
    df["timestamp"] = pd.to_datetime(df["timestamp"], format='mixed')
    df = df.sort_values("timestamp").reset_index(drop=True)
    print(f"Loaded {len(df)} rows từ {path}")
    return df


def normalize(df: pd.DataFrame) -> np.ndarray:
    """Min-max normalize 4 features → numpy array [N, 4] dtype float32."""
    cols = ["temperature", "humidity", "co2_ppm", "light_raw"]
    arr  = np.zeros((len(df), N_FEATURES), dtype=np.float32)
    for i, col in enumerate(cols):
        lo, hi = FEATURE_RANGES[col]
        arr[:, i] = ((df[col].values.astype(np.float32) - lo) / (hi - lo)).clip(0.0, 1.0)
    return arr


def build_sequences(arr: np.ndarray, horizon: int) -> tuple:
    """
    Tạo cặp (X, y):
      X[i] = arr[i : i+N_WINDOW]           shape [N_WINDOW, N_FEATURES]
      y[i] = arr[i+N_WINDOW+horizon-1, :2] shape [2]  — (temp, co2) tại t+horizon

    Trả về X: [M, N_WINDOW, N_FEATURES], y: [M, 2]
    """
    N   = len(arr)
    end = N - N_WINDOW - horizon + 1
    if end <= 0:
        raise ValueError(f"Dữ liệu quá ngắn. Cần ít nhất {N_WINDOW + horizon} rows.")

    X = np.zeros((end, N_WINDOW, N_FEATURES), dtype=np.float32)
    y = np.zeros((end, N_OUTPUTS),            dtype=np.float32)

    for i in range(end):
        X[i] = arr[i : i + N_WINDOW]
        target_idx = i + N_WINDOW + horizon - 1
        y[i, 0] = arr[target_idx, 0]   # normalized temperature
        y[i, 1] = arr[target_idx, 2]   # normalized co2_ppm

    return X, y


def train_val_split(X, y, val_ratio=0.2):
    """Chia chronological (không shuffle — time-series)."""
    split = int(len(X) * (1.0 - val_ratio))
    return X[:split], X[split:], y[:split], y[split:]


# ===== Model =====

def build_model():
    """
    LSTM nhỏ, phù hợp Pi 3B+ sau khi convert TFLite.
    Input:  [batch, 10, 4]
    Output: [batch, 2]
    """
    import tensorflow as tf
    from tensorflow import keras

    inp   = keras.Input(shape=(N_WINDOW, N_FEATURES), name="sensor_window")
    x     = keras.layers.LSTM(64, return_sequences=False, name="lstm1")(inp)
    x     = keras.layers.Dropout(0.2)(x)
    x     = keras.layers.Dense(32, activation="relu", name="dense1")(x)
    out   = keras.layers.Dense(N_OUTPUTS, name="output")(x)

    model = keras.Model(inp, out)
    model.compile(
        optimizer=keras.optimizers.Adam(learning_rate=1e-3),
        loss="mse",
        metrics=["mae"],
    )
    model.summary()
    return model


# ===== Training =====

def train(data_path: str, output_dir: str, epochs: int, horizon: int) -> None:
    import tensorflow as tf

    tf.random.set_seed(42)
    np.random.seed(42)

    df  = load_csv(data_path)
    arr = normalize(df)

    print(f"Horizon = {horizon} bước ({horizon * 2}s = {horizon * 2 / 60:.1f} phút)")
    X, y = build_sequences(arr, horizon)
    print(f"Sequences: X={X.shape}, y={y.shape}")

    X_tr, X_val, y_tr, y_val = train_val_split(X, y)
    print(f"Train: {len(X_tr)}, Val: {len(X_val)}")

    model = build_model()

    callbacks = [
        tf.keras.callbacks.EarlyStopping(
            monitor="val_loss", patience=5, restore_best_weights=True, verbose=1
        ),
        tf.keras.callbacks.ReduceLROnPlateau(
            monitor="val_loss", factor=0.5, patience=3, verbose=1
        ),
    ]

    history = model.fit(
        X_tr, y_tr,
        validation_data=(X_val, y_val),
        epochs=epochs,
        batch_size=BATCH_SIZE,
        callbacks=callbacks,
        verbose=1,
    )

    # Lưu model
    os.makedirs(output_dir, exist_ok=True)
    model_path = os.path.join(output_dir, "model.h5")
    model.save(model_path)
    print(f"\nModel saved → {model_path}")

    # Evaluate
    val_loss, val_mae = model.evaluate(X_val, y_val, verbose=0)
    print(f"Val Loss (MSE): {val_loss:.6f}")
    print(f"Val MAE:        {val_mae:.6f}")

    # Plot training curve
    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    axes[0].plot(history.history["loss"],     label="Train Loss")
    axes[0].plot(history.history["val_loss"], label="Val Loss")
    axes[0].set_title("Loss (MSE)")
    axes[0].legend()
    axes[0].grid(True)

    axes[1].plot(history.history["mae"],     label="Train MAE")
    axes[1].plot(history.history["val_mae"], label="Val MAE")
    axes[1].set_title("MAE")
    axes[1].legend()
    axes[1].grid(True)

    fig.tight_layout()
    plot_path = os.path.join(output_dir, "training_curve.png")
    fig.savefig(plot_path, dpi=100)
    print(f"Training curve → {plot_path}")

    # Sample predictions (denormalize để dễ đọc)
    preds  = model.predict(X_val[:5], verbose=0)
    t_lo, t_hi   = FEATURE_RANGES["temperature"]
    co2_lo, co2_hi = FEATURE_RANGES["co2_ppm"]
    print("\nSample predictions (denormalized):")
    print(f"{'Pred Temp':>12}  {'True Temp':>12}  {'Pred CO2':>10}  {'True CO2':>10}")
    for i in range(min(5, len(preds))):
        pt = preds[i, 0] * (t_hi - t_lo) + t_lo
        tt = y_val[i, 0] * (t_hi - t_lo) + t_lo
        pc = preds[i, 1] * (co2_hi - co2_lo) + co2_lo
        tc = y_val[i, 1] * (co2_hi - co2_lo) + co2_lo
        print(f"{pt:12.2f}  {tt:12.2f}  {pc:10.0f}  {tc:10.0f}")


# ===== CLI =====

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train LSTM sensor prediction model")
    parser.add_argument("--data",      default="tools/training/data/sensor_data.csv",
                        help="CSV file path")
    parser.add_argument("--output",    default="src/edge_gateway/models",
                        help="Output directory for model.h5")
    parser.add_argument("--epochs",    type=int, default=DEFAULT_EPOCHS)
    parser.add_argument("--horizon",   type=int, default=HORIZON,
                        help="Prediction horizon (số bước, mỗi bước = 2s)")
    args = parser.parse_args()

    if not os.path.exists(args.data):
        print(f"[ERROR] Không tìm thấy file dữ liệu: {args.data}", file=sys.stderr)
        print("Hãy chạy: python scripts/seed_db.py --db sensor_data.db --hours 24", file=sys.stderr)
        print("Sau đó export CSV bằng: sqlite3 sensor_data.db '.mode csv' '.output data.csv' 'SELECT * FROM sensor_readings;'", file=sys.stderr)
        sys.exit(1)

    train(args.data, args.output, args.epochs, args.horizon)
