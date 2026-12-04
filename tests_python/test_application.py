import json
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from qsc_live_better.activity import load_activity
from qsc_live_better.application import build_application_draft, validate_application_draft
from qsc_live_better.config import load_booking_rules
from qsc_live_better.room_filter import choose_room, filter_rooms
from qsc_live_better.rooms import load_rooms

ROOT = Path(__file__).resolve().parents[1]
ACTIVITY_CONFIG = ROOT / "config" / "activity.json"
TARGET_DATE = date(2026, 12, 5)


class ApplicationDraftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = load_booking_rules(ROOT / "config" / "default.json")
        cls.activity = load_activity(ACTIVITY_CONFIG)
        rooms = load_rooms(ROOT / "tests_python" / "fixtures" / "rooms.json")
        cls.candidates = filter_rooms(rooms, cls.rules, TARGET_DATE)
        cls.room = cls.candidates[0]
        cls.draft = build_application_draft(cls.room, cls.rules, cls.activity, TARGET_DATE)

    def validate(self, draft):
        return validate_application_draft(draft, self.rules, self.candidates)

    def test_builds_valid_json_serializable_draft(self):
        self.assertEqual(self.validate(self.draft), {})
        payload = json.loads(json.dumps(self.draft.to_dict(), ensure_ascii=False))
        self.assertEqual(payload, {
            "target_date": "2026-12-05",
            "room_id": self.room.room_id,
            "room_capacity": self.room.seats,
            "periods": [11, 12, 13],
            "activity_name": self.activity.activity_name,
            "contact_name": self.activity.contact_name,
            "contact_phone": self.activity.contact_phone,
            "reason": self.activity.reason,
            "details": self.activity.details,
            "other_colleges_attend": True,
        })

    def test_seeded_room_selection_is_reproducible(self):
        first = choose_room(self.candidates, rng=Random(42))
        second = choose_room(self.candidates, rng=Random(42))
        self.assertEqual(first, second)
        self.assertIn(first, self.candidates)

    def test_empty_candidates_returns_no_room(self):
        self.assertIsNone(choose_room([], rng=Random(42)))

    def test_missing_activity_fields_are_reported_by_name(self):
        original = json.loads(ACTIVITY_CONFIG.read_text(encoding="utf-8"))
        with TemporaryDirectory() as directory:
            path = Path(directory) / "activity.json"
            for field in ("activity_name", "contact_name", "contact_phone", "reason"):
                with self.subTest(field=field):
                    data = original.copy()
                    del data[field]
                    path.write_text(json.dumps(data), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, f"缺少活动字段 {field}"):
                        load_activity(path)

    def test_blank_activity_fields_are_reported_together(self):
        activity = replace(self.activity, activity_name="", contact_name=" ",
                           contact_phone="", reason=" ")
        self.assertEqual(
            self.validate(replace(self.draft, activity=activity)),
            {
                "activity_name": "必须填写非空文本",
                "contact_name": "必须填写非空文本",
                "contact_phone": "必须填写非空文本",
                "reason": "必须填写非空文本",
            },
        )

    def test_details_require_twenty_characters_without_outer_spaces(self):
        for length in (19, 20):
            with self.subTest(length=length):
                activity = replace(self.activity, details=f"  {'测' * length}  ")
                errors = self.validate(replace(self.draft, activity=activity))
                if length == 19:
                    self.assertEqual(errors, {"details": "去除首尾空白后至少需要 20 个字符"})
                else:
                    self.assertEqual(errors, {})

    def test_cross_college_flag_must_match_configured_boolean(self):
        for value in (False, "true"):
            with self.subTest(value=value):
                activity = replace(self.activity, other_colleges_attend=value)
                self.assertIn(
                    "other_colleges_attend", self.validate(replace(self.draft, activity=activity))
                )

    def test_room_must_come_from_candidates(self):
        self.assertIn("room_id", self.validate(replace(self.draft, room_id="MOCK-OTHER-BUILDING")))

    def test_room_capacity_must_match_selected_candidate(self):
        self.assertIn("room_capacity", self.validate(replace(self.draft, room_capacity=99)))

    def test_date_must_fall_on_configured_weekday(self):
        sunday = replace(self.draft, target_date=date(2026, 12, 6))
        self.assertEqual(self.validate(sunday), {"target_date": "日期必须符合预约星期（6）"})

    def test_candidate_must_be_available_on_draft_date(self):
        next_saturday = replace(self.draft, target_date=date(2026, 12, 12))
        self.assertEqual(
            self.validate(next_saturday),
            {"target_date": "候选教室在该日期缺少必需的可用节次"},
        )

    def test_periods_must_match_configured_periods_exactly(self):
        for periods in ((11, 12), (10, 11, 12, 13), (11, 11, 12, 13)):
            with self.subTest(periods=periods):
                self.assertIn("periods", self.validate(replace(self.draft, periods=periods)))
