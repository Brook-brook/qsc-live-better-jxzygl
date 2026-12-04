from pathlib import Path

from ._json import (
    read_json,
    require_object,
    require_periods,
    require_positive_int,
    require_text,
)
from .models import BookingRules


def load_booking_rules(path: str | Path) -> BookingRules:
    """读取预约配置。星期一到星期日对应整数 1 到 7。"""
    path = Path(path)
    data = require_object(read_json(path), str(path))
    try:
        building = require_text(data["building"], f"{path}: building")
        room_type = require_text(data["room_type"], f"{path}: room_type")
        min_seats = require_positive_int(data["min_seats"], f"{path}: min_seats")
        max_seats = require_positive_int(data["max_seats"], f"{path}: max_seats")
        weekday = require_positive_int(data["weekday"], f"{path}: weekday")
        required_periods = require_periods(data["required_periods"], f"{path}: required_periods")
        other_colleges_attend = data["other_colleges_attend"]
    except KeyError as exc:
        raise ValueError(f"{path}：缺少配置字段 {exc.args[0]}") from exc

    if min_seats > max_seats:
        raise ValueError(f"{path}：min_seats 不能大于 max_seats")
    if weekday > 7:
        raise ValueError(f"{path}: weekday：必须在 1–7 之间")
    if not isinstance(other_colleges_attend, bool):
        raise ValueError(f"{path}: other_colleges_attend：必须是 true 或 false")

    return BookingRules(
        building=building,
        room_type=room_type,
        min_seats=min_seats,
        max_seats=max_seats,
        weekday=weekday,
        required_periods=required_periods,
        other_colleges_attend=other_colleges_attend,
    )
