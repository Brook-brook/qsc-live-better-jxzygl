from pathlib import Path

from ._json import read_json, require_object, require_text
from .models import ActivityInfo


def load_activity(path: str | Path) -> ActivityInfo:
    """读取本地活动信息并检查必填字段的类型。"""
    path = Path(path)
    data = require_object(read_json(path), str(path))
    try:
        activity_name = require_text(data["activity_name"], f"{path}: activity_name")
        contact_name = require_text(data["contact_name"], f"{path}: contact_name")
        contact_phone = require_text(data["contact_phone"], f"{path}: contact_phone")
        reason = require_text(data["reason"], f"{path}: reason")
        details = require_text(data["details"], f"{path}: details")
        other_colleges_attend = data["other_colleges_attend"]
    except KeyError as exc:
        raise ValueError(f"{path}：缺少活动字段 {exc.args[0]}") from exc

    if type(other_colleges_attend) is not bool:
        raise ValueError(f"{path}: other_colleges_attend：必须是 true 或 false")

    return ActivityInfo(
        activity_name=activity_name,
        contact_name=contact_name,
        contact_phone=contact_phone,
        reason=reason,
        details=details,
        other_colleges_attend=other_colleges_attend,
    )
