"""
test_ai_engine.py — Test AI Engine: sliding window logic + inference stub.

Quy tắc: Mock tflite_runtime.interpreter — không load file .tflite thật.
"""
import sys
import os
import numpy as np
import pytest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../src/edge_gateway"))

from core.state_manager import StateManager
from core.sliding_window import to_model_input, normalize_sample
from core.ai_engine import AIEngine


# -------------------------------------------------------------------- #
# sliding_window utilities                                              #
# -------------------------------------------------------------------- #

class TestToModelInput:
    def _make_snapshot(self, n):
        return [[25.0 + i * 0.1, 60.0, 400 + i, 2048] for i in range(n)]

    def test_none_input_returns_none(self):
        assert to_model_input(None) is None

    def test_incomplete_window_returns_none(self):
        snap = self._make_snapshot(9)
        assert to_model_input(snap, n_window=10) is None

    def test_full_window_returns_correct_shape(self):
        snap = self._make_snapshot(10)
        result = to_model_input(snap, n_window=10)
        assert result is not None
        assert result.shape == (1, 10, 4)
        assert result.dtype == np.float32

    def test_extra_samples_uses_last_n(self):
        """Nếu snapshot có > N mẫu, phải dùng N mẫu cuối cùng."""
        snap = self._make_snapshot(15)
        result = to_model_input(snap, n_window=10)
        assert result is not None
        assert result.shape == (1, 10, 4)
        # Mẫu đầu tiên trong result phải là mẫu thứ 5 trong snap
        assert result[0, 0, 0] == pytest.approx(snap[5][0], abs=1e-3)

    def test_normalize_sample_range(self):
        sample = [-40.0, 0.0, 400.0, 0.0]
        norm = normalize_sample(sample)
        assert norm[0] == pytest.approx(0.0)
        assert norm[1] == pytest.approx(0.0)

        sample2 = [85.0, 100.0, 8192.0, 4095.0]
        norm2 = normalize_sample(sample2)
        assert norm2[0] == pytest.approx(1.0)
        assert norm2[1] == pytest.approx(1.0)


# -------------------------------------------------------------------- #
# AIEngine                                                              #
# -------------------------------------------------------------------- #

class TestAIEngine:
    @pytest.fixture
    def mock_interpreter(self):
        interp = MagicMock()
        interp.get_input_details.return_value  = [{"index": 0, "shape": [1, 10, 4]}]
        interp.get_output_details.return_value = [{"index": 1, "shape": [1, 2]}]
        interp.get_tensor.return_value = np.array([[26.5, 520.0]], dtype=np.float32)
        return interp

    @pytest.fixture
    def engine(self, mock_interpreter, tmp_path):
        """AIEngine với model path giả và interpreter mock."""
        fake_model = tmp_path / "model.tflite"
        fake_model.write_bytes(b"\x00")  # File rỗng, sẽ bị mock

        with patch("core.ai_engine.os.path.exists", return_value=True), \
             patch("core.ai_engine.AIEngine._load_model"):
            ai = AIEngine(str(fake_model))
            ai._interpreter     = mock_interpreter
            ai._input_details   = [{"index": 0, "shape": [1, 10, 4]}]
            ai._output_details  = [{"index": 1}]
        return ai

    def test_none_input_returns_none_no_crash(self, engine):
        """Window chưa đủ mẫu → infer(None) phải return None, không raise."""
        result = engine.infer(None)
        assert result is None

    def test_valid_input_returns_prediction(self, engine):
        """Window đủ mẫu → trả về dict có đủ các key."""
        inp = np.zeros((1, 10, 4), dtype=np.float32)
        result = engine.infer(inp)
        assert result is not None
        assert "predicted_temp_10m"  in result
        assert "predicted_co2_10m"   in result
        assert "suggested_action"    in result

    def test_prediction_values_match_mock_output(self, engine):
        """Giá trị output phải map đúng từ mock interpreter."""
        inp = np.zeros((1, 10, 4), dtype=np.float32)
        result = engine.infer(inp)
        assert result["predicted_temp_10m"] == pytest.approx(26.5, abs=0.1)
        assert result["predicted_co2_10m"]  == 520

    def test_suggested_action_fan_on_for_high_co2(self, engine):
        """Khi CO2 dự đoán > 1000ppm → suggested_action phải là SET_FAN."""
        engine._interpreter.get_tensor.return_value = np.array(
            [[25.0, 1200.0]], dtype=np.float32
        )
        inp = np.zeros((1, 10, 4), dtype=np.float32)
        result = engine.infer(inp)
        assert result["suggested_action"] == "SET_FAN"

    def test_no_model_returns_none(self):
        """Không có model file → is_ready() = False, infer() = None."""
        with patch("core.ai_engine.os.path.exists", return_value=False):
            ai = AIEngine("/nonexistent/model.tflite")
        assert ai.is_ready() is False
        inp = np.zeros((1, 10, 4), dtype=np.float32)
        assert ai.infer(inp) is None

    def test_interpreter_exception_returns_none(self, engine):
        """Interpreter crash → phải return None, không crash thread."""
        engine._interpreter.invoke.side_effect = RuntimeError("Tensor error")
        inp = np.zeros((1, 10, 4), dtype=np.float32)
        result = engine.infer(inp)
        assert result is None


# -------------------------------------------------------------------- #
# StateManager × AIEngine integration                                   #
# -------------------------------------------------------------------- #

class TestStateManagerWindowIntegration:
    def _push_n_samples(self, state: StateManager, n: int):
        for i in range(n):
            state.update_sensor_data({
                "timestamp":   "2026-03-25T00:00:00",
                "temperature": 25.0 + i * 0.1,
                "humidity":    60.0,
                "co2_ppm":     400,
                "light_raw":   2048,
                "fan_duty":    0,
                "led_status":  0,
            })

    def test_window_none_before_10(self):
        state = StateManager()
        self._push_n_samples(state, 9)
        assert state.get_window_snapshot() is None

    def test_window_available_after_10(self):
        state = StateManager()
        self._push_n_samples(state, 10)
        snap = state.get_window_snapshot()
        assert snap is not None
        result = to_model_input(snap)
        assert result is not None
        assert result.shape == (1, 10, 4)
