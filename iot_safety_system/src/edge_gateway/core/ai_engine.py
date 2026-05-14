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

# Ngưỡng phân loại — phải khớp với classify_risk() trong train_lstm.py
# Normal:  CO2 < 700ppm  VÀ Temp < 27°C
# Warning: CO2 700-1600  HOẶC Temp 27-33°C   → bật quạt
# Danger:  CO2 > 1600ppm HOẶC Temp > 33°C    → alert khẩn cấp
CO2_WARNING_PPM    = 700.0   # Ngưỡng vào Warning
CO2_DANGER_PPM     = 1600.0  # Ngưỡng vào Danger
TEMP_WARNING_C     = 27.0    # Ngưỡng vào Warning
TEMP_DANGER_C      = 33.0    # Ngưỡng vào Danger
TEMP_SAFE_C        = 25.0    # Dưới mức này → giảm quạt

# Dải để denormalize output (phải khớp với dải dùng khi train)
_TEMP_MIN, _TEMP_MAX = -40.0,  85.0
_CO2_MIN,  _CO2_MAX  = 400.0, 8192.0


class AIEngine:
    """Load model TFLite một lần, infer nhiều lần."""

    def __init__(self, model_path: str):
        import threading
        self._lock = threading.Lock()
        self._interpreter = None
        self._input_details  = None
        self._output_details = None
        self._model_path = model_path
        self._load_model()

    def hot_reload(self, new_model_path: str) -> bool:
        """Thread-safe reload model không cần restart Flask."""
        with self._lock:
            try:
                try:
                    from ai_edge_litert.interpreter import Interpreter
                except ImportError:
                    from tflite_runtime.interpreter import Interpreter
                
                new_interp = Interpreter(model_path=new_model_path)
                new_interp.allocate_tensors()
                
                self._interpreter = new_interp
                self._input_details  = new_interp.get_input_details()
                self._output_details = new_interp.get_output_details()
                logger.info("Hot-reload model thành công: %s", new_model_path)
                return True
            except Exception as e:
                logger.error("Hot-reload thất bại: %s", e)
                return False

    def _load_model(self) -> None:
        if not os.path.exists(self._model_path):
            logger.warning("Model file not found: %s — AI inference disabled", self._model_path)
            return
        try:
            # Chỉ import khi cần — tránh crash nếu tflite-runtime không có
            try:
                from ai_edge_litert.interpreter import Interpreter  # Python 3.12+ / aarch64
            except ImportError:
                from tflite_runtime.interpreter import Interpreter  # Pi OS cũ / armv7l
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
            with self._lock:
                self._interpreter.set_tensor(
                    self._input_details[0]["index"], model_input
                )
                self._interpreter.invoke()

                output = self._interpreter.get_tensor(
                    self._output_details[0]["index"]
                )
            # Output shape: [1, 2] → [norm_temp, norm_co2] — denormalize về actual units
            pred_temp = float(output[0][0]) * (_TEMP_MAX - _TEMP_MIN) + _TEMP_MIN
            pred_co2  = float(output[0][1]) * (_CO2_MAX  - _CO2_MIN)  + _CO2_MIN

            suggested = self._decide_action(pred_temp, pred_co2)
            risk_score = self._compute_risk_score(pred_temp, pred_co2)

            return {
                "predicted_temp_10m": round(pred_temp, 1),
                "predicted_co2_10m":  round(pred_co2),
                "suggested_action":   suggested,
                "risk_score":         risk_score,
            }
        except Exception as e:
            logger.error("Inference error: %s", e)
            return None

    @staticmethod
    def _compute_risk_score(pred_temp: float, pred_co2: float) -> float:
        """
        Tính Risk Score 0.0–1.0 dựa trên predicted temp và CO2.
        Dùng weighted normalization:
          - CO2 đóng góp 60%: 400ppm=0.0, 2000ppm=1.0
          - Temp đóng góp 40%: 20°C=0.0, 40°C=1.0
        Score cuối = clip(weighted_sum, 0.0, 1.0)
        """
        co2_score  = (pred_co2  - 400.0)  / (2000.0 - 400.0)   # [400, 2000] → [0, 1]
        temp_score = (pred_temp - 20.0)   / (40.0   - 20.0)    # [20, 40]   → [0, 1]
        score = 0.6 * co2_score + 0.4 * temp_score
        return round(max(0.0, min(1.0, score)), 3)

    @staticmethod
    def _decide_action(pred_temp: float, pred_co2: float) -> str:
        """Gợi ý action dựa trên mức độ nguy hiểm dự đoán.
        Khớp với ngưỡng classify_risk() trong train_lstm.py.
        """
        if pred_co2 > CO2_DANGER_PPM or pred_temp > TEMP_DANGER_C:
            return "ALERT_DANGER"   # Cảnh báo khẩn cấp
        if pred_co2 > CO2_WARNING_PPM or pred_temp > TEMP_WARNING_C:
            return "SET_FAN"        # Bật quạt thông gió
        if pred_temp < TEMP_SAFE_C:
            return "NONE"
        return "NONE"
