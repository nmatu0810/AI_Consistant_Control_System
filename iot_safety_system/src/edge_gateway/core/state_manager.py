"""
StateManager — Kho trạng thái trung tâm, thread-safe.

Là nguồn sự thật duy nhất giữa uart_thread, ai_engine và Flask routes.
Tất cả truy cập đọc/ghi đều qua class này — không dùng biến global trần.
"""
import threading
import time
from collections import deque
from typing import Optional


class StateManager:
    """Thread-safe state container cho toàn bộ Edge Gateway."""

    N_WINDOW = 10   # Số mẫu cần tích lũy trước khi AI có thể infer

    def __init__(self):
        self._lock = threading.Lock()

        # Dữ liệu mới nhất từ UART (None = chưa có dữ liệu hợp lệ)
        self._latest_data: Optional[dict] = None
        self._last_rx_time: float = 0.0

        # Sliding window cho AI input: deque tự drop phần tử cũ khi đầy
        self._window: deque = deque(maxlen=self.N_WINDOW)

        # Kết quả dự đoán từ AI (None = chưa infer)
        self._ai_prediction: Optional[dict] = None

        # Chế độ điều khiển
        self._mode: str = "AUTO"  # "AUTO" | "MANUAL"

        # Cache lệnh actuator gần nhất đã gửi (4 trường đầy đủ)
        self._actuator_cache: dict = {
            "fan_duty": 0,
            "light_status": "OFF",
            "buzzer_status": "OFF",
            "mist_status": "OFF",
        }

    # ---------------------------------------------------------------- #
    # UART Thread ghi vào đây                                          #
    # ---------------------------------------------------------------- #

    def update_sensor_data(self, data: dict) -> None:
        """Gọi từ uart_thread sau khi parse thành công một DATA frame."""
        with self._lock:
            self._latest_data = data.copy()
            self._last_rx_time = time.monotonic()
            # Đẩy vào sliding window: [temp, hum, co2, light] — 4 features cho AI
            sample = [
                data["temperature"],
                data["humidity"],
                float(data["co2_ppm"]),
                float(data["light_raw"]),
            ]
            self._window.append(sample)

    def update_actuator_cache(self, fan_duty: int = None, light_status: str = None,
                              buzzer_status: str = None, mist_status: str = None) -> None:
        """Cập nhật một phần hoặc toàn bộ actuator cache. Chỉ overwrite các trường được truyền vào."""
        with self._lock:
            if fan_duty is not None:
                self._actuator_cache["fan_duty"] = fan_duty
            if light_status is not None:
                self._actuator_cache["light_status"] = light_status
            if buzzer_status is not None:
                self._actuator_cache["buzzer_status"] = buzzer_status
            if mist_status is not None:
                self._actuator_cache["mist_status"] = mist_status

    # ---------------------------------------------------------------- #
    # AI Engine ghi vào đây                                            #
    # ---------------------------------------------------------------- #

    def update_ai_prediction(self, prediction: Optional[dict]) -> None:
        with self._lock:
            self._ai_prediction = prediction

    def get_window_snapshot(self) -> Optional[list]:
        """
        Trả về list N_WINDOW × 4 nếu đủ mẫu, None nếu chưa đủ.
        AI Engine gọi hàm này để lấy input.
        """
        with self._lock:
            if len(self._window) < self.N_WINDOW:
                return None
            return list(self._window)  # Trả về copy

    # ---------------------------------------------------------------- #
    # Flask Routes đọc từ đây                                          #
    # ---------------------------------------------------------------- #

    def get_latest_data(self) -> Optional[dict]:
        with self._lock:
            return self._latest_data.copy() if self._latest_data else None

    def get_ai_prediction(self) -> Optional[dict]:
        with self._lock:
            return self._ai_prediction.copy() if self._ai_prediction else None

    def get_actuator_cache(self) -> dict:
        with self._lock:
            return self._actuator_cache.copy()

    def get_mode(self) -> str:
        with self._lock:
            return self._mode

    def set_mode(self, mode: str) -> None:
        assert mode in ("AUTO", "MANUAL")
        with self._lock:
            self._mode = mode

    def is_uart_connected(self) -> bool:
        """True nếu đã nhận frame hợp lệ trong vòng 10 giây."""
        with self._lock:
            if self._last_rx_time == 0.0:
                return False
            return (time.monotonic() - self._last_rx_time) < 10.0

    def seconds_since_last_rx(self) -> float:
        with self._lock:
            if self._last_rx_time == 0.0:
                return float("inf")
            return time.monotonic() - self._last_rx_time

    def is_window_ready(self) -> bool:
        with self._lock:
            return len(self._window) >= self.N_WINDOW

    def window_size(self) -> int:
        with self._lock:
            return len(self._window)
