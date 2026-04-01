"""
export_tflite.py — Chuyển đổi model Keras (.h5) sang TensorFlow Lite (.tflite).

Hỗ trợ:
  - Float32 (mặc định): giữ nguyên độ chính xác
  - Dynamic-range quantization: giảm ~75% kích thước, tốt cho Pi 3B+
  - INT8 full quantization: cần representative dataset (chạy nhanh nhất trên CPU)

Output .tflite sẽ được copy sang src/edge_gateway/models/ để gateway sử dụng.

Sử dụng:
    # Không quantize
    python tools/training/export_tflite.py --model src/edge_gateway/models/model.h5

    # Dynamic-range quantize (khuyến nghị)
    python tools/training/export_tflite.py --model src/edge_gateway/models/model.h5 --quant dynamic

    # INT8 full quantize (cần data)
    python tools/training/export_tflite.py --model src/edge_gateway/models/model.h5 --quant int8 --data tools/training/data/sensor_data.csv
"""
import argparse
import os
import sys
import shutil

import numpy as np

# ===== Constants — phải khớp với train_lstm.py =====
N_WINDOW   = 10
N_FEATURES = 4

FEATURE_RANGES = {
    "temperature": (-40.0, 85.0),
    "humidity":    (0.0,   100.0),
    "co2_ppm":     (400.0, 8192.0),
    "light_raw":   (0.0,   4095.0),
}


# ===== Load CSV cho representative dataset (INT8) =====

def load_representative_data(csv_path: str, n_samples: int = 200):
    """
    Tạo representative dataset từ CSV để calibrate INT8 quantization.
    Trả về generator mà TFLiteConverter cần.
    """
    import pandas as pd

    df = pd.read_csv(csv_path)
    if "ts" in df.columns:
        df = df.rename(columns={"ts": "timestamp"})
    cols = ["temperature", "humidity", "co2_ppm", "light_raw"]
    arr  = df[cols].dropna().values.astype(np.float32)

    # Normalize
    for i, col in enumerate(cols):
        lo, hi = FEATURE_RANGES[col]
        arr[:, i] = ((arr[:, i] - lo) / (hi - lo)).clip(0.0, 1.0)

    # Lấy n_samples sequences ngẫu nhiên từ dataset
    np.random.seed(42)
    max_idx  = len(arr) - N_WINDOW
    indices  = np.random.choice(max_idx, size=min(n_samples, max_idx), replace=False)
    samples  = [arr[i : i + N_WINDOW][np.newaxis] for i in indices]  # [1, 10, 4]

    def representative_dataset():
        for s in samples:
            yield [s.astype(np.float32)]

    return representative_dataset


# ===== Conversion =====

def convert(model_path: str, output_path: str, quant_mode: str,
            csv_path: str = None) -> None:
    import tensorflow as tf

    print(f"Loading model from: {model_path}")
    model = tf.keras.models.load_model(model_path, compile=False)
    model.summary()

    # Kiểm tra input/output shape
    inp_shape = model.input_shape   # (None, 10, 4)
    out_shape = model.output_shape  # (None, 2)
    print(f"Input shape:  {inp_shape}")
    print(f"Output shape: {out_shape}")

    assert inp_shape[1:] == (N_WINDOW, N_FEATURES), \
        f"Input shape không khớp! Cần (None, {N_WINDOW}, {N_FEATURES}), got {inp_shape}"

    # Kỹ thuật Rã Vòng Lặp (Unroll) để tương thích 100% với Raspberry Pi TFLite-Runtime
    import keras
    inputs = keras.layers.Input(shape=(N_WINDOW, N_FEATURES), name="sensor_window")
    x = keras.layers.LSTM(64, unroll=True, name="lstm1")(inputs)
    x = keras.layers.Dropout(0.2, name="dropout")(x)
    x = keras.layers.Dense(32, activation='relu', name="dense1")(x)
    outputs = keras.layers.Dense(2, activation='linear', name="output")(x)
    unrolled_model = keras.Model(inputs, outputs)
    
    # Nạp "bộ não" đã qua huấn luyện từ model cũ sang model Unroll
    unrolled_model.set_weights(model.get_weights())

    # TFLite converter bằng Graph Unrolled
    converter = tf.lite.TFLiteConverter.from_keras_model(unrolled_model)
    # TFLITE_BUILTINS là đủ vì vòng lặp LSTM đã bị rã thành các phép toán tĩnh
    converter.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS]

    if quant_mode == "none":
        print("Chế độ: Float32 (không quantize)")

    elif quant_mode == "dynamic":
        print("Chế độ: Dynamic-range quantization")
        converter.optimizations = [tf.lite.Optimize.DEFAULT]

    elif quant_mode == "int8":
        if not csv_path or not os.path.exists(csv_path):
            print("[ERROR] INT8 quantization cần --data <csv_path>", file=sys.stderr)
            sys.exit(1)
        print("Chế độ: INT8 full quantization")
        converter.optimizations = [tf.lite.Optimize.DEFAULT]
        converter.representative_dataset = load_representative_data(csv_path)
        converter.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS, tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
        converter.inference_input_type  = tf.float32   # Giữ float input/output
        converter.inference_output_type = tf.float32   # để tương thích với gateway
    else:
        print(f"[ERROR] Quant mode không hợp lệ: {quant_mode}", file=sys.stderr)
        sys.exit(1)

    print("\nConverting...")
    tflite_model = converter.convert()

    # Ghi file
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "wb") as f:
        f.write(tflite_model)

    size_kb = len(tflite_model) / 1024
    print(f"\nTFLite model saved → {output_path}")
    print(f"Kích thước: {size_kb:.1f} KB")

    # So sánh kích thước với .h5 gốc
    h5_size_kb = os.path.getsize(model_path) / 1024
    print(f"H5 gốc:     {h5_size_kb:.1f} KB")
    if h5_size_kb > 0:
        ratio = size_kb / h5_size_kb * 100
        print(f"Tỷ lệ:      {ratio:.1f}% so với .h5")


# ===== Verify .tflite hoạt động =====

def verify_tflite(tflite_path: str) -> None:
    """Chạy inference thử để đảm bảo file .tflite không bị lỗi."""
    try:
        import tflite_runtime.interpreter as tflite
        Interpreter = tflite.Interpreter
    except ImportError:
        import tensorflow as tf
        Interpreter = tf.lite.Interpreter

    print(f"\nVerify {tflite_path}...")
    interp = Interpreter(model_path=tflite_path)
    interp.allocate_tensors()

    inp_details = interp.get_input_details()
    out_details = interp.get_output_details()

    print(f"Input:  index={inp_details[0]['index']}, shape={inp_details[0]['shape']}, dtype={inp_details[0]['dtype'].__name__}")
    print(f"Output: index={out_details[0]['index']}, shape={out_details[0]['shape']}, dtype={out_details[0]['dtype'].__name__}")

    # Test với random input
    dummy = np.random.rand(1, N_WINDOW, N_FEATURES).astype(np.float32)
    interp.set_tensor(inp_details[0]["index"], dummy)
    interp.invoke()
    output = interp.get_tensor(out_details[0]["index"])
    print(f"Test inference output: temp={output[0,0]:.4f}, co2={output[0,1]:.4f} (normalized)")
    print("Verify OK.")


# ===== CLI =====

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Export Keras model to TFLite")
    parser.add_argument("--model",   required=True,
                        help="Path đến model.h5")
    parser.add_argument("--output",  default=None,
                        help="Path lưu .tflite (mặc định: cùng thư mục với .h5)")
    parser.add_argument("--quant",   default="dynamic",
                        choices=["none", "dynamic", "int8"],
                        help="Quantization mode")
    parser.add_argument("--data",    default=None,
                        help="CSV data path (chỉ cần khi --quant int8)")
    parser.add_argument("--no-verify", action="store_true",
                        help="Bỏ qua bước verify")
    args = parser.parse_args()

    if not os.path.exists(args.model):
        print(f"[ERROR] Không tìm thấy model: {args.model}", file=sys.stderr)
        sys.exit(1)

    # Xác định output path
    if args.output is None:
        base       = os.path.splitext(args.model)[0]
        quant_tag  = "" if args.quant == "none" else f"_{args.quant}"
        args.output = f"{base}{quant_tag}.tflite"

    convert(args.model, args.output, args.quant, args.data)

    if not args.no_verify:
        verify_tflite(args.output)

    # Copy sang models/ trong gateway nếu chưa ở đó
    gateway_models = "src/edge_gateway/models"
    if os.path.abspath(os.path.dirname(args.output)) != os.path.abspath(gateway_models):
        os.makedirs(gateway_models, exist_ok=True)
        dest = os.path.join(gateway_models, os.path.basename(args.output))
        shutil.copy2(args.output, dest)
        print(f"\nCopied → {dest}")
