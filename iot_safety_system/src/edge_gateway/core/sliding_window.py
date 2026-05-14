"""
sliding_window.py — Buffer N mẫu gần nhất, trả về numpy array khi đủ mẫu.

NOTE: StateManager đã tích hợp deque sliding window nội bộ.
Module này cung cấp hàm tiện ích để chuyển window snapshot → numpy array
đúng shape [1, N, 4] cho TFLite interpreter.
"""
import numpy as np
from typing import Optional


def to_model_input(window_snapshot: Optional[list],
                   n_window: int = 10) -> Optional[np.ndarray]:
    """
    Chuyển window snapshot từ StateManager sang numpy array đúng shape.
    Normalize từng mẫu về [0, 1] — model được train trên dữ liệu đã normalize.

    Args:
        window_snapshot: list N × 4 [temp, hum, co2, light] (raw) từ StateManager.
        n_window:        Số mẫu cần thiết (phải khớp với model input shape).

    Returns:
        np.ndarray shape [1, n_window, 4] dtype float32 đã normalize, hoặc None.
    """
    if window_snapshot is None:
        return None
    if len(window_snapshot) < n_window:
        return None

    normalized = [normalize_sample(s) for s in window_snapshot[-n_window:]]
    arr = np.array(normalized, dtype=np.float32)  # (N, 4)
    return arr.reshape(1, n_window, 4)             # (1, N, 4)


def normalize_sample(sample: list,
                     temp_range: tuple = (-40.0, 85.0),
                     hum_range:  tuple = (0.0, 100.0),
                     co2_range:  tuple = (400.0, 8192.0),
                     light_range: tuple = (0.0, 4095.0)) -> list:
    """
    Min-max normalize 1 mẫu [temp, hum, co2, light] về [0, 1].
    Áp dụng trước khi đưa vào model nếu model được train trên dữ liệu normalized.

    Sử dụng nếu export_tflite.py không tích hợp normalization vào graph.
    """
    def norm(v, lo, hi):
        return (v - lo) / (hi - lo) if hi != lo else 0.0

    return [
        norm(sample[0], *temp_range),
        norm(sample[1], *hum_range),
        norm(sample[2], *co2_range),
        norm(sample[3], *light_range),
    ]
