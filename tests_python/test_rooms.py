import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from qsc_live_better.rooms import load_rooms


FIXTURE = Path(__file__).with_name("fixtures") / "rooms.json"


class RoomDataTests(unittest.TestCase):
    def setUp(self):
        temp_dir = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(temp_dir) / "rooms.json"
        self.room = json.loads(FIXTURE.read_text(encoding="utf-8"))[0]

    def write_data(self, value):
        self.path.write_text(json.dumps(value), encoding="utf-8")

    def test_loads_mock_rooms_and_converts_dates_and_periods(self):
        rooms = load_rooms(FIXTURE)
        self.assertGreaterEqual(len(rooms), 10)
        self.assertEqual(rooms[0].available_periods_by_date[date(2026, 12, 5)], {11, 12, 13})

    def test_rejects_wrong_root_type(self):
        self.write_data(self.room)
        with self.assertRaisesRegex(ValueError, "rooms.json.*教室数据必须是列表"):
            load_rooms(self.path)

    def test_rejects_missing_required_field(self):
        del self.room["available_periods_by_date"]
        self.write_data([self.room])
        with self.assertRaisesRegex(ValueError, r"rooms\[0\].*缺少教室字段 available_periods_by_date"):
            load_rooms(self.path)

    def test_rejects_invalid_seat_count(self):
        self.room["seats"] = "30"
        self.write_data([self.room])
        with self.assertRaisesRegex(ValueError, r"rooms\[0\]\.seats.*正整数"):
            load_rooms(self.path)

    def test_rejects_invalid_availability(self):
        for availability in (
            [],
            {"2026-02-30": [11]},
            {"20261205": [11]},
            {"2026-12-05": [True]},
        ):
            with self.subTest(availability=availability):
                self.room["available_periods_by_date"] = availability
                self.write_data([self.room])
                with self.assertRaisesRegex(ValueError, r"rooms\[0\]\.available_periods_by_date"):
                    load_rooms(self.path)
