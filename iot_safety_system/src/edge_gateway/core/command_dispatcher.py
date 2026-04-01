"""
command_dispatcher.py — So sánh dự đoán AI với ngưỡng, đưa CMD vào Queue.

Chỉ hoạt động khi mode = AUTO.
Không ghi vào serial trực tiếp — đẩy chuỗi frame vào command_queue,
uart_thread tự nhặt ra gửi.
"""
import logging
import queue
from typing import Optional

from .state_manager import StateManager
from .ai_engine import AIEngine
from .sliding_window import to_model_input

logger = logging.getLogger(__name__)

# Ngưỡng tự động kích hoạt quạt
AUTO_FAN_CO2_HIGH  = 1000   # ppm
AUTO_FAN_TEMP_HIGH = 30.0   # °C
AUTO_FAN_DUTY_HIGH = 80     # % duty khi ngưỡng bị vượt

AUTO_FAN_CO2_LOW   = 600    # ppm
AUTO_FAN_TEMP_LOW  = 26.0   # °C
AUTO_FAN_DUTY_LOW  = 0      # % duty khi điều kiện bình thường


def _build_cmd_frame(action: str, value: str) -> str:
    """Build CMD frame với checksum — tránh import vòng tròn."""
    payload = f"CMD:{action}:{value}"
    xor_val = 0
    for c in payload:
        xor_val ^= ord(c)
    return f"{payload}*{xor_val:02X}\n"


class CommandDispatcher:
    def __init__(self, state: StateManager,
                 cmd_queue: queue.Queue,
                 ai_engine: AIEngine):
        self._state     = state
        self._cmd_queue = cmd_queue
        self._ai        = ai_engine

    def run_inference(self) -> None:
        """
        Gọi định kỳ từ APScheduler (mỗi 2 giây).
        1. Lấy window snapshot
        2. Chạy AI inference
        3. Cập nhật prediction vào StateManager
        4. Nếu AUTO mode → dispatch CMD nếu cần
        """
        snapshot = self._state.get_window_snapshot()
        model_input = to_model_input(snapshot, n_window=StateManager.N_WINDOW)
        prediction = self._ai.infer(model_input)

        self._state.update_ai_prediction(prediction)

        if self._state.get_mode() != "AUTO":
            return  # MANUAL mode — không gửi lệnh tự động

        # Lấy dữ liệu thực tế hiện tại để quyết định
        current = self._state.get_latest_data()
        if current is None:
            return

        self._auto_fan_control(current, prediction)

    def _auto_fan_control(self, current: dict,
                          prediction: Optional[dict]) -> None:
        """Logic đơn giản: dựa trên cả giá trị hiện tại + dự đoán."""
        temp = current.get("temperature", 0.0)
        co2  = current.get("co2_ppm", 400)

        # Ưu tiên dự đoán nếu có
        pred_temp = prediction.get("predicted_temp_10m", temp) if prediction else temp
        pred_co2  = prediction.get("predicted_co2_10m", co2)  if prediction else co2

        if pred_temp > AUTO_FAN_TEMP_HIGH or pred_co2 > AUTO_FAN_CO2_HIGH:
            self._dispatch("SET_FAN", str(AUTO_FAN_DUTY_HIGH))
            self._state.update_actuator_cache(AUTO_FAN_DUTY_HIGH, "OFF")
            logger.info("AUTO: FAN %d%% (T=%.1f CO2=%d)", AUTO_FAN_DUTY_HIGH, pred_temp, pred_co2)
        elif pred_temp < AUTO_FAN_TEMP_LOW and pred_co2 < AUTO_FAN_CO2_LOW:
            self._dispatch("SET_FAN", str(AUTO_FAN_DUTY_LOW))
            self._state.update_actuator_cache(AUTO_FAN_DUTY_LOW, "OFF")

    def dispatch_manual(self, action: str, value: str) -> None:
        """Flask gọi hàm này khi POST /api/command ở MANUAL mode."""
        self._dispatch(action, value)
        if action == "SET_FAN":
            self._state.update_actuator_cache(int(value), self._state.get_actuator_cache()["light_status"])
        elif action == "SET_LED":
            status = "ON" if value == "1" else "OFF"
            self._state.update_actuator_cache(self._state.get_actuator_cache()["fan_duty"], status)

    def _dispatch(self, action: str, value: str) -> None:
        frame = _build_cmd_frame(action, value)
        try:
            self._cmd_queue.put_nowait(frame)
        except queue.Full:
            logger.warning("CMD queue full — dropped: %s:%s", action, value)
