from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class BookingRules:
    building: str
    room_type: str
    min_seats: int
    max_seats: int
    weekday: int
    required_periods: frozenset[int]
    other_colleges_attend: bool


@dataclass
class Room:
    room_id: str
    building: str
    room_type: str
    seats: int
    available_periods_by_date: dict[date, frozenset[int]]
