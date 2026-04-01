"""
ai_engine.py — TFLite inference engine cho Raspberry Pi 3B+.

Quy tắc bắt buộc:
- Chỉ dùng tflite_runtime.interpreter, KHÔNG import tensorflow.
- Trả về None nếu sliding window chưa đủ mẫu.
- Không raise exception ra ngoài — log và return None.
"""
import logging
import os
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)

# Ngưỡng để quyết định suggested_action
CO2_THRESHOLD_PPM  = 1000.0  # > 1000ppm → bật quạt
TEMP_THRESHOLD_C   = 30.0    # > 30°C → tăng quạt
TEMP_SAFE_C        = 26.0    # < 26°C → có thể giảm quạt


class AIEngine:
    """Load model TFLite một lần, infer nhiều lần."""

    def __init__(self, model_path: str):
        self._interpreter = None
        self._input_details  = None
        self._output_details = None
        self._model_path = model_path
        self._load_model()

    def _load_model(self) -> None:
        if not os.path.exists(self._model_path):
            logger.warning("Model file not found: %s — AI inference disabled", self._model_path)
            return
        try:
            # Chỉ import khi cần — tránh crash nếu tflite-runtime không có
            from tflite_runtime.interpreter import Interpreter
            self._interpreter = Interpreter(model_path=self._model_path)
            self._interpreter.allocate_tensors()
            self._input_details  = self._interpreter.get_input_details()
            self._output_details = self._interpreter.get_output_details()
            logger.info("TFLite model loaded: %s | input shape: %s",
                        self._model_path, self._input_details[0]["shape"])
        except Exception as e:
            logger.error("Failed to load TFLite model: %s", e)
            self._interpreter = None

    def is_ready(self) -> bool:
        return self._interpreter is not None

    def infer(self, model_input: Optional[np.ndarray]) -> Optional[dict]:
        """
        Chạy inference.

        Args:
            model_input: numpy array shape [1, N, 4] từ sliding_window.to_model_input().
                         None nếu window chưa đủ mẫu.

        Returns:
            dict với predicted_co2_10m, predicted_temp_10m, suggested_action
            hoặc None nếu không thể infer.
        """
        if model_input is None:
            return None  # Chưa đủ mẫu — không làm gì, không raise
        if self._interpreter is None:
            return None  # Model chưa load

        try:
            self._interpreter.set_tensor(
                self._input_details[0]["index"], model_input
            )
            self._interpreter.invoke()

            output = self._interpreter.get_tensor(
                self._output_details[0]["index"]
            )
            # Output shape: [1, 2] → [predicted_temp, predicted_co2]
            pred_temp = float(output[0][0])
            pred_co2  = float(output[0][1])

            suggested = self._decide_action(pred_temp, pred_co2)

            return {
                "predicted_temp_10m": round(pred_temp, 1),
                "predicted_co2_10m":  round(pred_co2),
                "suggested_action":   suggested,
            }
        except Exception as e:
            logger.error("Inference error: %s", e)
            return None

    @staticmethod
    def _decide_action(pred_temp: float, pred_co2: float) -> str:
        """Heuristic đơn giản để gợi ý action từ dự đoán."""
        if pred_co2 > CO2_THRESHOLD_PPM or pred_temp > TEMP_THRESHOLD_C:
            return "SET_FAN"
        if pred_temp < TEMP_SAFE_C and pred_co2 < CO2_THRESHOLD_PPM:
            return "NONE"
        return "NONE"
