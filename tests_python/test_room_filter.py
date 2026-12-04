import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path

from qsc_live_better.config import load_booking_rules
from qsc_live_better.room_filter import filter_rooms
from qsc_live_better.rooms import load_rooms


DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "config" / "default.json"
FIXTURE = Path(__file__).with_name("fixtures") / "rooms.json"
SATURDAY = date(2026, 12, 5)


class RoomFilterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = load_booking_rules(DEFAULT_CONFIG)
        cls.rooms = load_rooms(FIXTURE)
        cls.by_id = {room.room_id: room for room in cls.rooms}

    def test_accepts_inclusive_seat_limits(self):
        for seats in (30, 100):
            with self.subTest(seats=seats):
                room = self.by_id[f"MOCK-{seats:03}"]
                self.assertEqual(filter_rooms([room], self.rules, SATURDAY), [room])

    def test_rejects_seat_counts_outside_limits(self):
        for seats in (29, 101):
            with self.subTest(seats=seats):
                room = self.by_id[f"MOCK-{seats:03}"]
                self.assertEqual(filter_rooms([room], self.rules, SATURDAY), [])

    def test_rejects_other_buildings(self):
        room = self.by_id["MOCK-OTHER-BUILDING"]
        self.assertEqual(filter_rooms([room], self.rules, SATURDAY), [])

    def test_rejects_other_room_types(self):
        room = self.by_id["MOCK-OTHER-TYPE"]
        self.assertEqual(filter_rooms([room], self.rules, SATURDAY), [])

    def test_requires_every_period(self):
        for period in (11, 12, 13):
            with self.subTest(missing_period=period):
                room = self.by_id[f"MOCK-NO-{period}"]
                self.assertEqual(filter_rooms([room], self.rules, SATURDAY), [])

    def test_uses_availability_for_the_explicit_date(self):
        room = self.by_id["MOCK-OTHER-DATE"]
        self.assertEqual(filter_rooms([room], self.rules, SATURDAY), [])
        self.assertEqual(filter_rooms([room], self.rules, date(2026, 12, 12)), [room])

    def test_rejects_wrong_weekday_even_with_availability(self):
        sunday = date(2026, 12, 6)
        room = replace(
            self.by_id["MOCK-050"],
            available_periods_by_date={sunday: frozenset({11, 12, 13})},
        )
        self.assertEqual(filter_rooms([room], self.rules, sunday), [])

    def test_returns_empty_list_without_candidates(self):
        self.assertEqual(filter_rooms([], self.rules, SATURDAY), [])
        self.assertEqual(filter_rooms(self.rooms, self.rules, date(2026, 12, 19)), [])

    def test_uses_given_rules_instead_of_default_values(self):
        rules = replace(
            self.rules,
            building="北四教学楼",
            min_seats=40,
            max_seats=50,
            required_periods=frozenset({12}),
        )
        room = self.by_id["MOCK-OTHER-BUILDING"]
        self.assertEqual(filter_rooms(self.rooms, rules, SATURDAY), [room])

    def test_filters_all_mock_rooms_in_input_order(self):
        candidates = filter_rooms(self.rooms, self.rules, SATURDAY)
        self.assertEqual(
            [room.room_id for room in candidates], ["MOCK-030", "MOCK-050", "MOCK-100"]
        )
