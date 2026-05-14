"""
train_rf.py — Huấn luyện Random Forest dự đoán nhiệt độ và CO2.

Dùng để so sánh baseline với LSTM, không cần TFLite (chạy qua joblib).
Lưu ý: RF không hỗ trợ TFLite nên chỉ dùng cho phân tích, không deploy lên Pi.

Input:  10 mẫu × 4 features → flatten → 40 features
Output: [predicted_temp_10m, predicted_co2_10m]

Sử dụng:
    python tools/training/train_rf.py --data tools/training/data/sensor_data.csv
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from sklearn.ensemble import RandomForestRegressor
from sklearn.multioutput import MultiOutputRegressor
from sklearn.model_selection import train_test_split
from sklearn.metrics import (
    mean_absolute_error, mean_squared_error,
    classification_report, confusion_matrix, accuracy_score
)
from sklearn.preprocessing import MinMaxScaler
import joblib
import seaborn as sns

# ===== Constants =====
N_WINDOW    = 10
N_FEATURES  = 4
HORIZON     = 300    # 300 × 2s = 10 phút


# ===== Data loading =====

def load_csv(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    if "ts" in df.columns and "timestamp" not in df.columns:
        df = df.rename(columns={"ts": "timestamp"})
    required = ["timestamp", "temperature", "humidity", "co2_ppm", "light_raw"]
    for col in required:
        if col not in df.columns:
            raise ValueError(f"CSV thiếu cột: {col}")
    df = df[required].dropna().reset_index(drop=True)
    df["timestamp"] = pd.to_datetime(df["timestamp"], format='mixed')
    df = df.sort_values("timestamp").reset_index(drop=True)
    print(f"Loaded {len(df)} rows")
    return df


def build_features(arr: np.ndarray, horizon: int) -> tuple:
    """
    Tạo feature matrix bằng cách flatten sliding window.
    X[i] = arr[i : i+N_WINDOW].flatten()  shape [N_WINDOW * N_FEATURES]
    y[i] = [temp, co2] tại i+N_WINDOW+horizon-1
    """
    N   = len(arr)
    end = N - N_WINDOW - horizon + 1
    if end <= 0:
        raise ValueError(f"Dữ liệu quá ngắn. Cần ít nhất {N_WINDOW + horizon} rows.")

    X = np.zeros((end, N_WINDOW * N_FEATURES), dtype=np.float32)
    y = np.zeros((end, 2),                     dtype=np.float32)

    for i in range(end):
        X[i] = arr[i : i + N_WINDOW].flatten()
        t_idx = i + N_WINDOW + horizon - 1
        y[i, 0] = arr[t_idx, 0]   # temperature
        y[i, 1] = arr[t_idx, 2]   # co2_ppm

    return X, y


def add_stat_features(X_flat: np.ndarray, arr_raw: np.ndarray, end: int) -> np.ndarray:
    """
    Thêm thống kê đặc trưng: mean, std, min, max của mỗi feature trong window.
    Giúp RF học tốt hơn so với chỉ dùng raw values.
    """
    stats = []
    for i in range(end):
        window = arr_raw[i : i + N_WINDOW]         # [10, 4]
        feat   = np.concatenate([
            window.mean(axis=0),   # 4 means
            window.std(axis=0),    # 4 stds
            window.min(axis=0),    # 4 mins
            window.max(axis=0),    # 4 maxs
            window[-1] - window[0],# 4 deltas (trend)
        ])
        stats.append(feat)
    stats_arr = np.array(stats, dtype=np.float32)
    return np.concatenate([X_flat, stats_arr], axis=1)


# ===== Training =====

def train(data_path: str, output_dir: str, horizon: int) -> None:
    np.random.seed(42)

    df   = load_csv(data_path)
    cols = ["temperature", "humidity", "co2_ppm", "light_raw"]
    arr  = df[cols].values.astype(np.float32)

    # Scale features
    scaler = MinMaxScaler()
    arr_sc = scaler.fit_transform(arr)

    print(f"Horizon = {horizon} bước ({horizon * 2 / 60:.1f} phút)")

    end    = len(arr) - N_WINDOW - horizon + 1
    X_flat, y = build_features(arr_sc, horizon)
    X          = add_stat_features(X_flat, arr_sc, end)
    print(f"Feature matrix: X={X.shape}, y={y.shape}")

    # Chronological split (không shuffle)
    split   = int(len(X) * 0.8)
    X_tr, X_val = X[:split], X[split:]
    y_tr, y_val = y[:split], y[split:]
    print(f"Train: {len(X_tr)}, Val: {len(X_val)}")

    # ---- Huấn luyện ----
    print("\nHuấn luyện Random Forest...")
    rf = MultiOutputRegressor(
        RandomForestRegressor(
            n_estimators=200,
            max_depth=15,
            min_samples_split=4,
            min_samples_leaf=2,
            n_jobs=-1,
            random_state=42,
            verbose=0,
        ),
        n_jobs=2,
    )
    rf.fit(X_tr, y_tr)

    # ---- Đánh giá ----
    preds = rf.predict(X_val)

    # Denormalize để tính metric thực tế
    scaler_temp = scaler.scale_[0]; scaler_temp_min = scaler.min_[0]
    scaler_co2  = scaler.scale_[2]; scaler_co2_min  = scaler.min_[2]

    def denorm_temp(v):  return (v - scaler_temp_min) / scaler_temp
    def denorm_co2(v):   return (v - scaler_co2_min)  / scaler_co2

    # sklearn MinMaxScaler: X_scaled = X * scale_ + min_
    # → X_original = (X_scaled - min_) / scale_
    pred_temp = (preds[:, 0] - scaler.min_[0]) / scaler.scale_[0]
    true_temp = (y_val[:, 0] - scaler.min_[0]) / scaler.scale_[0]
    pred_co2  = (preds[:, 1] - scaler.min_[2]) / scaler.scale_[2]
    true_co2  = (y_val[:, 1] - scaler.min_[2]) / scaler.scale_[2]

    mae_temp = mean_absolute_error(true_temp, pred_temp)
    mae_co2  = mean_absolute_error(true_co2,  pred_co2)
    rmse_temp = np.sqrt(mean_squared_error(true_temp, pred_temp))
    rmse_co2  = np.sqrt(mean_squared_error(true_co2,  pred_co2))

    print(f"\n{'Metric':<12} {'Temperature':>14} {'CO2 (ppm)':>12}")
    print(f"{'MAE':<12} {mae_temp:>14.3f} {mae_co2:>12.1f}")
    print(f"{'RMSE':<12} {rmse_temp:>14.3f} {rmse_co2:>12.1f}")

    # --- Classification Metrics ---
    def classify_risk(pt, pc):
        """Normal=0, Warning=1, Danger=2
        Normal:  CO2 < 700  VÀ Temp < 27
        Warning: CO2 700-1600 HOẶC Temp 27-33
        Danger:  CO2 > 1600 HOẶC Temp > 33
        """
        labels = np.zeros(len(pt), dtype=int)
        for i in range(len(pt)):
            t, c = float(pt[i]), float(pc[i])
            if c > 1600 or t > 33:
                labels[i] = 2
            elif c > 700 or t > 27:
                labels[i] = 1
        return labels

    true_labels = classify_risk(true_temp, true_co2)
    pred_labels = classify_risk(pred_temp, pred_co2)
    class_names = ["Normal", "Warning", "Danger"]

    print("\n" + "="*60)
    print("CLASSIFICATION METRICS (Ngưỡng Normal/Warning/Danger)")
    print("="*60)
    print(classification_report(true_labels, pred_labels,
                                labels=[0, 1, 2],
                                target_names=class_names, digits=4, zero_division=0))
    acc = accuracy_score(true_labels, pred_labels)
    print(f"Overall Accuracy: {acc:.4f} ({acc*100:.2f}%)")

    # Confusion Matrix
    cm = confusion_matrix(true_labels, pred_labels, labels=[0, 1, 2])
    fig_cm, ax_cm = plt.subplots(figsize=(6, 5))
    try:
        sns.heatmap(cm, annot=True, fmt="d", cmap="Greens",
                    xticklabels=class_names, yticklabels=class_names, ax=ax_cm)
    except Exception:
        ax_cm.imshow(cm, cmap="Greens")
    ax_cm.set_xlabel("Predicted")
    ax_cm.set_ylabel("True")
    ax_cm.set_title("RF Confusion Matrix")
    fig_cm.tight_layout()
    cm_path = os.path.join(output_dir, "rf_confusion_matrix.png")
    fig_cm.savefig(cm_path, dpi=100)
    plt.close(fig_cm)
    print(f"Confusion Matrix → {cm_path}")

    # ---- Feature importance ----
    # Lấy feature importance từ estimator đầu tiên (temperature)
    fi = rf.estimators_[0].feature_importances_
    feature_names = []
    for i in range(N_WINDOW):
        for j, c in enumerate(cols):
            feature_names.append(f"t-{N_WINDOW-i}_{c[:4]}")
    for stat in ["mean", "std", "min", "max", "delta"]:
        for c in cols:
            feature_names.append(f"{stat}_{c[:4]}")

    top_idx = np.argsort(fi)[-15:]
    print("\nTop 15 features (temperature prediction):")
    for idx in reversed(top_idx):
        name = feature_names[idx] if idx < len(feature_names) else f"feat_{idx}"
        print(f"  {name:<30} {fi[idx]:.4f}")

    # ---- Lưu model ----
    os.makedirs(output_dir, exist_ok=True)
    model_path  = os.path.join(output_dir, "rf_model.pkl")
    scaler_path = os.path.join(output_dir, "rf_scaler.pkl")
    joblib.dump(rf,     model_path)
    joblib.dump(scaler, scaler_path)
    print(f"\nModel  → {model_path}")
    print(f"Scaler → {scaler_path}")

    # ---- Plot predictions vs actual ----
    n_plot = min(500, len(pred_temp))
    fig, axes = plt.subplots(2, 1, figsize=(14, 8), sharex=True)

    axes[0].plot(true_temp[:n_plot], label="True Temp (°C)", alpha=0.8)
    axes[0].plot(pred_temp[:n_plot], label="Pred Temp (°C)", alpha=0.8, linestyle="--")
    axes[0].set_ylabel("Nhiệt độ (°C)")
    axes[0].legend()
    axes[0].grid(True)
    axes[0].set_title(f"RF Prediction — Temperature (MAE={mae_temp:.3f}°C)")

    axes[1].plot(true_co2[:n_plot], label="True CO₂ (ppm)", alpha=0.8, color="red")
    axes[1].plot(pred_co2[:n_plot], label="Pred CO₂ (ppm)", alpha=0.8, color="orange", linestyle="--")
    axes[1].set_ylabel("CO₂ (ppm)")
    axes[1].set_xlabel("Sample index")
    axes[1].legend()
    axes[1].grid(True)
    axes[1].set_title(f"RF Prediction — CO₂ (MAE={mae_co2:.1f} ppm)")

    fig.tight_layout()
    plot_path = os.path.join(output_dir, "rf_predictions.png")
    fig.savefig(plot_path, dpi=100)
    print(f"Plot → {plot_path}")


# ===== CLI =====

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train Random Forest sensor prediction model")
    parser.add_argument("--data",    default="tools/training/data/sensor_data.csv")
    parser.add_argument("--output",  default="tools/training/data")
    parser.add_argument("--horizon", type=int, default=HORIZON,
                        help="Prediction horizon steps (mỗi bước = 2s)")
    args = parser.parse_args()

    if not os.path.exists(args.data):
        print(f"[ERROR] Không tìm thấy: {args.data}", file=sys.stderr)
        sys.exit(1)

    train(args.data, args.output, args.horizon)
