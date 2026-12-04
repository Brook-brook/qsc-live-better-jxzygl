import json
import tempfile
import unittest
from pathlib import Path

from qsc_live_better.config import load_booking_rules
from qsc_live_better.models import BookingRules


DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "config" / "default.json"


class BookingRulesTests(unittest.TestCase):
    def setUp(self):
        temp_dir = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(temp_dir) / "rules.json"
        self.data = json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8"))

    def write_rules(self):
        self.path.write_text(json.dumps(self.data), encoding="utf-8")

    def test_loads_default_booking_rules(self):
        self.assertEqual(
            load_booking_rules(DEFAULT_CONFIG),
            BookingRules(
                building="北三教学楼",
                room_type="讲授型",
                min_seats=30,
                max_seats=100,
                weekday=6,
                required_periods=frozenset({11, 12, 13}),
                other_colleges_attend=True,
            ),
        )

    def test_rejects_missing_required_field(self):
        del self.data["building"]
        self.write_rules()
        with self.assertRaisesRegex(ValueError, "rules.json.*缺少配置字段 building"):
            load_booking_rules(self.path)

    def test_rejects_invalid_values(self):
        invalid_values = [
            ("building", " "),
            ("room_type", 123),
            ("min_seats", True),
            ("min_seats", 0),
            ("max_seats", 29),
            ("weekday", 0),
            ("weekday", 8),
            ("required_periods", []),
            ("required_periods", [11, 11]),
            ("required_periods", [11, 0]),
            ("required_periods", [11, "12"]),
            ("other_colleges_attend", "是"),
        ]
        for field, invalid_value in invalid_values:
            with self.subTest(field=field, value=invalid_value):
                original = self.data[field]
                self.data[field] = invalid_value
                self.write_rules()
                with self.assertRaisesRegex(ValueError, f"rules.json.*{field}"):
                    load_booking_rules(self.path)
                self.data[field] = original

    def test_reports_malformed_json_location(self):
        self.path.write_text("{\n  invalid\n}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, r"rules.json.*JSON 格式错误.*第 2 行"):
            load_booking_rules(self.path)

    def test_reports_missing_file(self):
        with self.assertRaisesRegex(ValueError, "rules.json.*无法读取"):
            load_booking_rules(self.path)
