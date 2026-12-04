import json
from pathlib import Path


def read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"{path}：JSON 格式错误（第 {exc.lineno} 行，第 {exc.colno} 列）：{exc.msg}"
        ) from exc
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"{path}：无法读取 UTF-8 文件：{exc}") from exc


def require_object(value: object, location: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{location}：必须是 JSON 对象")
    return value


def require_text(value: object, location: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{location}：必须是非空字符串")
    return value


def require_positive_int(value: object, location: str) -> int:
    if type(value) is not int or value < 1:
        raise ValueError(f"{location}：必须是正整数")
    return value


def require_periods(
    value: object, location: str, *, allow_empty: bool = False
) -> frozenset[int]:
    if not isinstance(value, list):
        raise ValueError(f"{location}：必须是节次列表")
    if not value and not allow_empty:
        raise ValueError(f"{location}：必须至少包含一个节次")
    periods = frozenset(
        require_positive_int(period, f"{location}[{index}]")
        for index, period in enumerate(value)
    )
    if len(periods) != len(value):
        raise ValueError(f"{location}：节次不能重复")
    return periods
