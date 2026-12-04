from collections.abc import Sequence
from datetime import date

from .models import ActivityInfo, ApplicationDraft, BookingRules, Room

MIN_DETAILS_LENGTH = 20


def build_application_draft(
    room: Room, rules: BookingRules, activity: ActivityInfo, target_date: date
) -> ApplicationDraft:
    """组合筛选出的教室、目标日期和活动信息。"""
    return ApplicationDraft(
        target_date=target_date,
        room_id=room.room_id,
        room_capacity=room.seats,
        periods=tuple(sorted(rules.required_periods)),
        activity=activity,
    )


def validate_application_draft(
    draft: ApplicationDraft, rules: BookingRules, candidates: Sequence[Room]
) -> dict[str, str]:
    """返回字段名称与错误原因，空字典表示全部通过。"""
    errors = {}
    activity = draft.activity
    required_text = {
        "activity_name": activity.activity_name,
        "contact_name": activity.contact_name,
        "contact_phone": activity.contact_phone,
        "reason": activity.reason,
    }
    for field, value in required_text.items():
        if not isinstance(value, str) or not value.strip():
            errors[field] = "必须填写非空文本"

    if not isinstance(activity.details, str) or len(activity.details.strip()) < MIN_DETAILS_LENGTH:
        errors["details"] = f"去除首尾空白后至少需要 {MIN_DETAILS_LENGTH} 个字符"
    if type(activity.other_colleges_attend) is not bool:
        errors["other_colleges_attend"] = "必须是 true 或 false"
    elif activity.other_colleges_attend != rules.other_colleges_attend:
        expected = "true" if rules.other_colleges_attend else "false"
        errors["other_colleges_attend"] = f"必须与预约规则一致（{expected}）"

    if draft.target_date.isoweekday() != rules.weekday:
        errors["target_date"] = f"日期必须符合预约星期（{rules.weekday}）"
    if (
        any(type(period) is not int for period in draft.periods)
        or frozenset(draft.periods) != rules.required_periods
        or len(draft.periods) != len(rules.required_periods)
    ):
        expected = "、".join(map(str, sorted(rules.required_periods)))
        errors["periods"] = f"必须完整且只包含第 {expected} 节"

    room = next((candidate for candidate in candidates if candidate.room_id == draft.room_id), None)
    if room is None:
        errors["room_id"] = "教室必须来自本次候选列表"
    else:
        if type(draft.room_capacity) is not int or draft.room_capacity != room.seats:
            errors["room_capacity"] = "必须与候选教室容量一致"
        if "target_date" not in errors and not rules.required_periods.issubset(
            room.available_periods_by_date.get(draft.target_date, ())
        ):
            errors["target_date"] = "候选教室在该日期缺少必需的可用节次"

    return errors
