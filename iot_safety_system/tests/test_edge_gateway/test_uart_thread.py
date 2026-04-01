"""
test_uart_thread.py — Test parse frame UART với serial giả.

Quy tắc: Mock toàn bộ serial.Serial — không kết nối phần cứng thật.
"""
import queue
import sys
import os
import pytest
from unittest.mock import MagicMock, patch, PropertyMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../src/edge_gateway"))

from core.state_manager import StateManager
from core.db_manager import DBManager
from core.uart_thread import UartThread, _verify_xor


# -------------------------------------------------------------------- #
# Fixtures                                                              #
# -------------------------------------------------------------------- #

@pytest.fixture
def state():
    return StateManager()


@pytest.fixture
def mock_db():
    db = MagicMock(spec=DBManager)
    db.cache_reading = MagicMock()
    return db


@pytest.fixture
def cmd_queue():
    return queue.Queue()


# -------------------------------------------------------------------- #
# _verify_xor                                                           #
# -------------------------------------------------------------------- #

class TestVerifyXor:
    def test_valid_frame(self):
        """Frame hợp lệ phải pass checksum."""
        payload = "DATA:25.3:60.1:412:2048:75:1"
        xval = 0
        for c in payload:
            xval ^= ord(c)
        frame = f"{payload}*{xval:02X}"
        assert _verify_xor(frame) is True

    def test_tampered_frame(self):
        """Frame bị sửa phải fail checksum."""
        frame = "DATA:25.3:60.1:412:2048:75:1*FF"
        assert _verify_xor(frame) is False

    def test_missing_star(self):
        """Frame thiếu dấu '*' phải fail."""
        assert _verify_xor("DATA:25.3:60.1:412:2048:75:1") is False

    def test_invalid_hex(self):
        """Checksum có ký tự không phải hex phải fail."""
        assert _verify_xor("DATA:25.3*ZZ") is False

    def test_empty_string(self):
        assert _verify_xor("") is False


# -------------------------------------------------------------------- #
# Frame parsing                                                         #
# -------------------------------------------------------------------- #

class TestFrameParsing:
    def _make_valid_data_frame(self):
        payload = "DATA:25.3:60.1:412:2048:75:1"
        xval = 0
        for c in payload:
            xval ^= ord(c)
        return f"{payload}*{xval:02X}\n"

    def test_valid_data_frame_updates_state(self, state, mock_db, cmd_queue):
        """Frame DATA hợp lệ phải cập nhật StateManager."""
        uart = UartThread("/dev/null", 115200, state, cmd_queue, mock_db)
        frame = self._make_valid_data_frame().strip()
        uart._process_frame(frame)

        data = state.get_latest_data()
        assert data is not None
        assert data["temperature"] == pytest.approx(25.3)
        assert data["humidity"]    == pytest.approx(60.1)
        assert data["co2_ppm"]     == 412
        assert data["light_raw"]   == 2048

    def test_valid_data_frame_caches_to_db(self, state, mock_db, cmd_queue):
        """Frame hợp lệ phải gọi db.cache_reading."""
        uart = UartThread("/dev/null", 115200, state, cmd_queue, mock_db)
        uart._process_frame(self._make_valid_data_frame().strip())
        mock_db.cache_reading.assert_called_once()

    def test_bad_checksum_drops_frame(self, state, mock_db, cmd_queue):
        """Frame sai checksum phải bị drop — state không thay đổi."""
        uart = UartThread("/dev/null", 115200, state, cmd_queue, mock_db)
        uart._process_frame("DATA:25.3:60.1:412:2048:75:1*FF")
        assert state.get_latest_data() is None
        mock_db.cache_reading.assert_not_called()

    def test_garbage_frame_no_crash(self, state, mock_db, cmd_queue):
        """Frame rác không được crash thread."""
        uart = UartThread("/dev/null", 115200, state, cmd_queue, mock_db)
        uart._process_frame("GARBAGE@@@###")
        uart._process_frame("")
        uart._process_frame("DATA:")
        # Không exception = pass

    def test_missing_newline_still_parsed(self, state, mock_db, cmd_queue):
        """Thread strip '\n' trước khi process — frame không có '\n' vẫn hợp lệ."""
        uart = UartThread("/dev/null", 115200, state, cmd_queue, mock_db)
        frame = self._make_valid_data_frame().strip()  # strip newline
        uart._process_frame(frame)
        assert state.get_latest_data() is not None


# -------------------------------------------------------------------- #
# Sliding window cập nhật đúng                                         #
# -------------------------------------------------------------------- #

class TestSlidingWindow:
    def _make_frame(self, temp=25.0, hum=60.0, co2=400, light=2048):
        payload = f"DATA:{temp:.1f}:{hum:.1f}:{co2}:{light}:0:0"
        xval = 0
        for c in payload:
            xval ^= ord(c)
        return f"{payload}*{xval:02X}"

    def test_window_not_ready_before_10_samples(self, state, mock_db, cmd_queue):
        uart = UartThread("/dev/null", 115200, state, cmd_queue, mock_db)
        for i in range(9):
            uart._process_frame(self._make_frame(temp=20.0 + i))
        assert not state.is_window_ready()
        assert state.get_window_snapshot() is None

    def test_window_ready_after_10_samples(self, state, mock_db, cmd_queue):
        uart = UartThread("/dev/null", 115200, state, cmd_queue, mock_db)
        for i in range(10):
            uart._process_frame(self._make_frame(temp=20.0 + i))
        assert state.is_window_ready()
        snap = state.get_window_snapshot()
        assert snap is not None
        assert len(snap) == 10

    def test_window_evicts_oldest_sample(self, state, mock_db, cmd_queue):
        uart = UartThread("/dev/null", 115200, state, cmd_queue, mock_db)
        for i in range(11):
            uart._process_frame(self._make_frame(temp=float(i)))
        snap = state.get_window_snapshot()
        # Mẫu đầu tiên (temp=0.0) phải bị đẩy ra, mẫu đầu tiên còn lại là temp=1.0
        assert snap[0][0] == pytest.approx(1.0)
