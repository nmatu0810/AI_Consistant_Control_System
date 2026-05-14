"""
rule_engine.py — Khối Rule Engine / Threshold Engine.

Thực thi trực tiếp khi đạt ngưỡng nguy hiểm (bypass AI).
Nạp rules từ config/rules.json, không cần restart để thay đổi ngưỡng.
"""
import json
import logging
import os
from typing import List, Tuple, Optional

logger = logging.getLogger(__name__)

# Đường dẫn mặc định tới file rules
_DEFAULT_RULES_PATH = os.path.join(
    os.path.dirname(__file__), "..", "config", "rules.json"
)


class RuleEngine:
    """
    Đánh giá các rules dựa trên dữ liệu cảm biến thực tế.
    Rules được nạp từ JSON, hỗ trợ hot-reload mỗi 60s.
    """

    def __init__(self, rules_path: str = _DEFAULT_RULES_PATH):
        self._rules_path = os.path.abspath(rules_path)
        self._rules: list = []
        self._last_mtime: float = 0.0
        self._load_rules()

    def _load_rules(self) -> None:
        """Đọc file rules.json, chỉ reload nếu file thay đổi."""
        try:
            mtime = os.path.getmtime(self._rules_path)
            if mtime == self._last_mtime:
                return
            with open(self._rules_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self._rules = data.get("rules", [])
            self._last_mtime = mtime
            logger.info("RuleEngine: loaded %d rules from %s",
                        len(self._rules), self._rules_path)
        except FileNotFoundError:
            logger.warning("RuleEngine: rules file not found: %s — using empty ruleset",
                           self._rules_path)
            self._rules = []
        except (json.JSONDecodeError, KeyError) as e:
            logger.error("RuleEngine: failed to parse rules: %s", e)

    def evaluate(self, data: dict) -> List[Tuple[str, str, str]]:
        """
        Đánh giá tất cả rules dựa trên dữ liệu cảm biến.

        Args:
            data: dict từ StateManager.get_latest_data() với các key:
                  temperature, humidity, co2_ppm, light_raw

        Returns:
            List of (action, value, level) cần dispatch ngay.
            level: "WARNING" hoặc "DANGER"
            Ví dụ: [("SET_FAN", "100", "DANGER"), ("SET_BUZZER", "1", "DANGER")]
        """
        self._load_rules()  # Check hot-reload

        results = []
        for rule in self._rules:
            try:
                field     = rule["field"]
                operator  = rule["operator"]
                threshold = float(rule["threshold"])
                action    = rule["action"]
                value     = str(rule["value"])
                level     = rule.get("level", "WARNING")

                sensor_val = data.get(field)
                if sensor_val is None:
                    continue

                triggered = False
                if operator == ">"  and float(sensor_val) >  threshold: triggered = True
                if operator == ">=" and float(sensor_val) >= threshold: triggered = True
                if operator == "<"  and float(sensor_val) <  threshold: triggered = True
                if operator == "<=" and float(sensor_val) <= threshold: triggered = True
                if operator == "==" and float(sensor_val) == threshold: triggered = True

                if triggered:
                    results.append((action, value, level))
                    logger.info("Rule fired: %s %s %.1f → %s:%s [%s]",
                                field, operator, threshold, action, value, level)

            except (KeyError, ValueError, TypeError) as e:
                logger.warning("RuleEngine: bad rule %s: %s", rule, e)

        # Sắp xếp DANGER lên trước WARNING
        results.sort(key=lambda x: 0 if x[2] == "DANGER" else 1)
        return results

    def has_danger(self, data: dict) -> bool:
        """Kiểm tra nhanh xem có bất kỳ DANGER rule nào kích hoạt không."""
        return any(level == "DANGER" for _, _, level in self.evaluate(data))
