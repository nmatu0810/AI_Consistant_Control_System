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
from sklearn.metrics import (
    classification_report, confusion_matrix, accuracy_score
)
import seaborn as sns

# ===== Constants =====
N_WINDOW    = 10     # Số bước thời gian input
N_FEATURES  = 4      # [temperature, humidity, co2_ppm, light_raw]
N_OUTPUTS   = 2      # [temperature, co2_ppm] tại t+HORIZON
HORIZON     = 30    # Dự đoán 300 bước = 300×2s = 10 phút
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


# ===== Classification Metrics (từ regression → phân loại ngưỡng) =====

def classify_risk(pred_temp: np.ndarray, pred_co2: np.ndarray) -> np.ndarray:
    """
    Chuyển output regression sang nhãn phân loại ngưỡng:
      0 = Normal:  CO2 < 700ppm  VÀ Temp < 27°C
      1 = Warning: CO2 700-1600  HOẶC Temp 27-33°C
      2 = Danger:  CO2 > 1600ppm HOẶC Temp > 33°C

    Cơ sở:
      - ASHRAE 62.1: CO2 < 700ppm trên nền ngoài trời (~400ppm) = không khí tốt
      - WHO: CO2 > 1000ppm = bắt đầu ảnh hưởng sức khoẻ
      - Temp > 33°C môi trường làm việc: nguy hiểm theo OSHA
    """
    labels = np.zeros(len(pred_temp), dtype=int)
    for i in range(len(pred_temp)):
        t, c = float(pred_temp[i]), float(pred_co2[i])
        if c > 1600 or t > 33:
            labels[i] = 2  # Danger
        elif c > 700 or t > 27:
            labels[i] = 1  # Warning
        else:
            labels[i] = 0  # Normal
    return labels


def print_classification_metrics(y_val: np.ndarray, preds: np.ndarray,
                                 output_dir: str,
                                 t_lo: float, t_hi: float,
                                 co2_lo: float, co2_hi: float) -> None:
    """In bảng F1/Precision/Recall/Accuracy và lưu Confusion Matrix."""
    # Denormalize
    true_temp = y_val[:, 0] * (t_hi - t_lo) + t_lo
    true_co2  = y_val[:, 1] * (co2_hi - co2_lo) + co2_lo
    pred_temp = preds[:, 0] * (t_hi - t_lo) + t_lo
    pred_co2  = preds[:, 1] * (co2_hi - co2_lo) + co2_lo

    true_labels = classify_risk(true_temp, true_co2)
    pred_labels = classify_risk(pred_temp, pred_co2)

    class_names = ["Normal", "Warning", "Danger"]

    print("\n" + "="*60)
    print("CLASSIFICATION METRICS (Ngưỡng Normal/Warning/Danger)")
    print("="*60)
    print(classification_report(true_labels, pred_labels,
                                labels=[0, 1, 2],
                                target_names=class_names,
                                digits=4, zero_division=0))
    acc = accuracy_score(true_labels, pred_labels)
    print(f"Overall Accuracy: {acc:.4f} ({acc*100:.2f}%)")

    # Confusion Matrix
    cm = confusion_matrix(true_labels, pred_labels, labels=[0, 1, 2])
    fig, ax = plt.subplots(figsize=(6, 5))
    try:
        sns.heatmap(cm, annot=True, fmt="d", cmap="Blues",
                    xticklabels=class_names, yticklabels=class_names, ax=ax)
    except Exception:
        ax.imshow(cm, cmap="Blues")
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    ax.set_title("LSTM Confusion Matrix")
    fig.tight_layout()
    cm_path = os.path.join(output_dir, "training_confusion_matrix.png")
    fig.savefig(cm_path, dpi=100)
    plt.close(fig)
    print(f"Confusion Matrix → {cm_path}")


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

    # ===== Sample Weights: ép model ưu tiên học Danger =====
    # Mỗi sample được gán trọng số theo mức độ nguy hiểm THỰC TẾ (y_tr)
    # Danger × 5 | Warning × 2 | Normal × 1
    t_lo_w, t_hi_w   = FEATURE_RANGES["temperature"]
    co2_lo_w, co2_hi_w = FEATURE_RANGES["co2_ppm"]
    true_temp_tr = y_tr[:, 0] * (t_hi_w - t_lo_w) + t_lo_w
    true_co2_tr  = y_tr[:, 1] * (co2_hi_w - co2_lo_w) + co2_lo_w
    true_labels_tr = classify_risk(true_temp_tr, true_co2_tr)
    sample_weights = np.where(true_labels_tr == 2, 5.0,      # Danger
                    np.where(true_labels_tr == 1, 2.0, 1.0)) # Warning / Normal
    print(f"Sample weight distribution: Normal={np.sum(true_labels_tr==0)}, "
          f"Warning={np.sum(true_labels_tr==1)}, Danger={np.sum(true_labels_tr==2)}")

    history = model.fit(
        X_tr, y_tr,
        validation_data=(X_val, y_val),
        epochs=epochs,
        batch_size=BATCH_SIZE,
        callbacks=callbacks,
        sample_weight=sample_weights,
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
    preds  = model.predict(X_val, verbose=0)
    t_lo, t_hi   = FEATURE_RANGES["temperature"]
    co2_lo, co2_hi = FEATURE_RANGES["co2_ppm"]
    print("\nSample predictions (denormalized, first 5):")
    print(f"{'Pred Temp':>12}  {'True Temp':>12}  {'Pred CO2':>10}  {'True CO2':>10}")
    for i in range(min(5, len(preds))):
        pt = preds[i, 0] * (t_hi - t_lo) + t_lo
        tt = y_val[i, 0] * (t_hi - t_lo) + t_lo
        pc = preds[i, 1] * (co2_hi - co2_lo) + co2_lo
        tc = y_val[i, 1] * (co2_hi - co2_lo) + co2_lo
        print(f"{pt:12.2f}  {tt:12.2f}  {pc:10.0f}  {tc:10.0f}")

    # --- Classification Metrics (F1 / Precision / Recall / Accuracy) ---
    print_classification_metrics(
        y_val, preds, output_dir,
        t_lo=t_lo, t_hi=t_hi,
        co2_lo=co2_lo, co2_hi=co2_hi,
    )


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
