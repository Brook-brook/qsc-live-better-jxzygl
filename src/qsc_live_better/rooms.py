from datetime import date
from pathlib import Path

from ._json import (
    read_json,
    require_object,
    require_periods,
    require_positive_int,
    require_text,
)
from .models import Room


def load_rooms(path: str | Path) -> list[Room]:
    """读取模拟教室列表。带有缺失或非法字段的记录会报告错误。"""
    path = Path(path)
    data = read_json(path)
    if not isinstance(data, list):
        raise ValueError(f"{path}：教室数据必须是列表")

    rooms = []
    for index, raw_room in enumerate(data):
        location = f"{path}: rooms[{index}]"
        room = require_object(raw_room, location)
        try:
            room_id = require_text(room["room_id"], f"{location}.room_id")
            building = require_text(room["building"], f"{location}.building")
            room_type = require_text(room["room_type"], f"{location}.room_type")
            seats = require_positive_int(room["seats"], f"{location}.seats")
            available_periods_by_date = _parse_availability(
                room["available_periods_by_date"],
                f"{location}.available_periods_by_date",
            )
        except KeyError as exc:
            raise ValueError(f"{location}：缺少教室字段 {exc.args[0]}") from exc
        rooms.append(
            Room(
                room_id=room_id,
                building=building,
                room_type=room_type,
                seats=seats,
                available_periods_by_date=available_periods_by_date,
            )
        )
    return rooms


def _parse_availability(value: object, location: str) -> dict[date, frozenset[int]]:
    periods_by_date = {}
    for date_text, periods in require_object(value, location).items():
        try:
            day = date.fromisoformat(date_text)
        except ValueError as exc:
            raise ValueError(f"{location}：无效日期 {date_text!r}，应为 YYYY-MM-DD") from exc
        if day.isoformat() != date_text:
            raise ValueError(f"{location}：无效日期格式 {date_text!r}，应为 YYYY-MM-DD")
        periods_by_date[day] = require_periods(
            periods, f"{location}[{date_text}]", allow_empty=True
        )
    return periods_by_date
