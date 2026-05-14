"""
command_dispatcher.py — So sánh dự đoán AI với ngưỡng, đưa CMD vào Queue.

Luồng xử lý mỗi 2s:
  1. RuleEngine đánh giá dữ liệu THỰC TẾ → dispatch ngay nếu DANGER/WARNING
  2. Nếu RuleEngine không kích hoạt DANGER → AI inference → dispatch theo risk_score
  3. AlertManager kiểm tra ngưỡng risk và gửi cảnh báo (cooldown 5 phút)

Không ghi vào serial trực tiếp — đẩy chuỗi frame vào command_queue,
uart_thread tự nhặt ra gửi.
"""
import logging
import queue
from typing import Optional

from .state_manager import StateManager
from .ai_engine import AIEngine
from .sliding_window import to_model_input
from .rule_engine import RuleEngine

logger = logging.getLogger(__name__)

# Ngưỡng risk_score để kích hoạt các hành động
RISK_DANGER   = 0.9   # Bật còi báo, quạt 100%
RISK_HIGH     = 0.7   # Quạt 80%
RISK_MEDIUM   = 0.4   # Quạt 50%
RISK_LOW      = 0.2   # Quạt tắt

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
                 ai_engine: AIEngine,
                 rule_engine: Optional[RuleEngine] = None,
                 alert_manager=None):
        self._state        = state
        self._cmd_queue    = cmd_queue
        self._ai           = ai_engine
        self._rule_engine  = rule_engine or RuleEngine()
        self._alert_manager = alert_manager  # Optional — None nếu chưa inject

    def run_inference(self) -> None:
        """
        Gọi định kỳ từ APScheduler (mỗi 2 giây).
        1. Lấy dữ liệu thực tế → chạy RuleEngine
        2. Nếu RuleEngine có DANGER → dispatch ngay, bỏ qua AI
        3. Nếu không → chạy AI inference → dispatch theo risk_score
        4. AlertManager gửi cảnh báo nếu cần
        """
        current = self._state.get_latest_data()
        if current is None:
            return

        current_mode = self._state.get_mode()

        # --- Bước 1: Rule Engine — CHỈ chạy ở AUTO mode ---
        # MANUAL mode: tôn trọng hoàn toàn lệnh của người dùng, không override
        has_danger = False
        if current_mode == "AUTO":
            rule_actions = self._rule_engine.evaluate(current)
            has_danger   = any(lvl == "DANGER" for _, _, lvl in rule_actions)

            if rule_actions:
                for action, value, level in rule_actions:
                    self._dispatch(action, value)
                    logger.info("RuleEngine [%s]: %s=%s", level, action, value)

                # Kích alert nếu là DANGER
                if has_danger and self._alert_manager:
                    co2  = current.get("co2_ppm", 0)
                    temp = current.get("temperature", 0)
                    msg  = f"Ngưỡng nguy hiểm! CO2={co2}ppm, Temp={temp}°C"
                    self._alert_manager.check_and_fire(1.0, current, "DANGER", msg)

        # --- Bước 2: AI Inference (chỉ chạy nếu AUTO và không có DANGER từ Rule Engine) ---
        if not has_danger:
            snapshot    = self._state.get_window_snapshot()
            model_input = to_model_input(snapshot, n_window=StateManager.N_WINDOW)
            prediction  = self._ai.infer(model_input)
            self._state.update_ai_prediction(prediction)

            if self._state.get_mode() == "AUTO" and prediction:
                self._auto_control_by_risk(current, prediction)

                # Alert nếu risk cao
                risk = prediction.get("risk_score", 0.0)
                if risk >= RISK_HIGH and self._alert_manager:
                    co2  = prediction.get("predicted_co2_10m", 0)
                    temp = prediction.get("predicted_temp_10m", 0)
                    level = "DANGER" if risk >= RISK_DANGER else "WARNING"
                    msg = (f"AI dự đoán: CO2={co2}ppm, Temp={temp}°C "
                           f"trong 10 phút (risk={risk:.2f})")
                    self._alert_manager.check_and_fire(risk, current, level, msg)
        else:
            # Cập nhật prediction với risk_score=1.0 khi có DANGER
            self._state.update_ai_prediction({"risk_score": 1.0, "suggested_action": "DANGER"})

    def _auto_control_by_risk(self, current: dict, prediction: dict) -> None:
        """Điều khiển actuator dựa trên risk_score thay vì ngưỡng thô."""
        risk = prediction.get("risk_score", 0.0)
        pred_temp = prediction.get("predicted_temp_10m", current.get("temperature", 0))
        pred_co2  = prediction.get("predicted_co2_10m", current.get("co2_ppm", 400))

        if risk >= RISK_DANGER:
            # Nguy hiểm cao: quạt 100% + còi báo + phun sương
            self._dispatch("SET_FAN",    "100")
            self._dispatch("SET_BUZZER", "1")
            self._dispatch("SET_MIST",   "1")
            self._state.update_actuator_cache(fan_duty=100, buzzer_status="ON", mist_status="ON")
            logger.info("AUTO DANGER: risk=%.2f, FAN=100%%, BUZZER=ON, MIST=ON", risk)

        elif risk >= RISK_HIGH:
            # Rủi ro cao: quạt 80%, tắt còi
            self._dispatch("SET_FAN",    "80")
            self._dispatch("SET_BUZZER", "0")
            self._state.update_actuator_cache(fan_duty=80, buzzer_status="OFF")
            logger.info("AUTO HIGH: risk=%.2f, FAN=80%%", risk)

        elif risk >= RISK_MEDIUM:
            # Rủi ro vừa: quạt 50%
            self._dispatch("SET_FAN", "50")
            self._state.update_actuator_cache(fan_duty=50)
            logger.info("AUTO MEDIUM: risk=%.2f, FAN=50%%", risk)

        elif pred_temp < AUTO_FAN_TEMP_LOW and pred_co2 < AUTO_FAN_CO2_LOW:
            # Điều kiện tốt: tắt quạt, tắt còi, tắt phun sương
            self._dispatch("SET_FAN",    "0")
            self._dispatch("SET_BUZZER", "0")
            self._dispatch("SET_MIST",   "0")
            self._state.update_actuator_cache(fan_duty=0, buzzer_status="OFF", mist_status="OFF")

    def dispatch_manual(self, action: str, value: str) -> None:
        """Flask gọi hàm này khi POST /api/command ở MANUAL mode."""
        self._dispatch(action, value)
        status_on  = "ON" if value == "1" else "OFF"
        if action == "SET_FAN":
            self._state.update_actuator_cache(fan_duty=int(value))
        elif action == "SET_LED":
            self._state.update_actuator_cache(light_status=status_on)
        elif action == "SET_BUZZER":
            self._state.update_actuator_cache(buzzer_status=status_on)
        elif action == "SET_MIST":
            self._state.update_actuator_cache(mist_status=status_on)

    def _dispatch(self, action: str, value: str) -> None:
        frame = _build_cmd_frame(action, value)
        try:
            self._cmd_queue.put_nowait(frame)
        except queue.Full:
            logger.warning("CMD queue full — dropped: %s:%s", action, value)
