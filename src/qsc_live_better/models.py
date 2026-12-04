from dataclasses import asdict, dataclass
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


@dataclass(frozen=True)
class ActivityInfo:
    activity_name: str
    contact_name: str
    contact_phone: str
    reason: str
    details: str
    other_colleges_attend: bool


@dataclass(frozen=True)
class ApplicationDraft:
    target_date: date
    room_id: str
    room_capacity: int
    periods: tuple[int, ...]
    activity: ActivityInfo

    def to_dict(self) -> dict[str, object]:
        """转换成可用 JSON 表示的数据，日期采用 YYYY-MM-DD。"""
        return {
            "target_date": self.target_date.isoformat(),
            "room_id": self.room_id,
            "room_capacity": self.room_capacity,
            "periods": list(self.periods),
            **asdict(self.activity),
        }
