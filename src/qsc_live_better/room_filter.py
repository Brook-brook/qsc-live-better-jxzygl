from collections.abc import Iterable
from datetime import date

from .models import BookingRules, Room


def filter_rooms(
    rooms: Iterable[Room], rules: BookingRules, target_date: date
) -> list[Room]:
    """筛选指定日期的候选教室，保留输入顺序。"""
    if target_date.isoweekday() != rules.weekday:
        return []

    return [
        room
        for room in rooms
        if room.building == rules.building
        and room.room_type == rules.room_type
        and rules.min_seats <= room.seats <= rules.max_seats
        and rules.required_periods.issubset(
            room.available_periods_by_date.get(target_date, ())
        )
    ]
