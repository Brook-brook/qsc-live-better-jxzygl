import argparse
import json
from datetime import date
from pathlib import Path
from random import Random

from .activity import load_activity
from .application import build_application_draft, validate_application_draft
from .config import load_booking_rules
from .models import ApplicationDraft, BookingRules
from .room_filter import choose_room, filter_rooms
from .rooms import load_rooms

WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def main() -> int:
    parser = argparse.ArgumentParser(description="教室借用本地模拟工具")
    commands = parser.add_subparsers(dest="command", required=True)
    dry_run = commands.add_parser("dry-run", help="用本地数据预览借用申请")
    dry_run.add_argument("--date", required=True, help="预约日期，格式 YYYY-MM-DD")
    dry_run.add_argument("--seed", type=int, help="固定随机选择的结果")
    dry_run.add_argument("--rules", type=Path, default=Path("config/default.json"))
    dry_run.add_argument("--rooms", type=Path, default=Path("tests_python/fixtures/rooms.json"))
    dry_run.add_argument("--activity", type=Path, default=Path("config/activity.json"))
    args = parser.parse_args()

    print("运行模式：DRY RUN")
    print(f"预约日期：{args.date}")
    try:
        target_date = date.fromisoformat(args.date)
        if target_date.isoformat() != args.date:
            raise ValueError
    except ValueError:
        return _show_result({"target_date": "请输入有效日期，格式为 YYYY-MM-DD"})

    try:
        rules = load_booking_rules(args.rules)
        _show_rules(rules)
        rooms = load_rooms(args.rooms)
    except ValueError as exc:
        return _show_result({"本地数据": str(exc)})

    candidates = filter_rooms(rooms, rules, target_date)
    print(f"全部候选教室（{len(candidates)} 间）")
    for candidate in candidates:
        print(f"  - {candidate.room_id}（{candidate.seats} 座）")

    room = choose_room(candidates, rng=Random(args.seed))
    if room is None:
        print("随机选择的教室：无")
        if target_date.isoweekday() != rules.weekday:
            return _show_result({"target_date": f"预约日期必须是{WEEKDAYS[rules.weekday - 1]}"})
        return _show_result({"room_id": "没有符合预约规则的候选教室"})

    print(f"随机选择的教室：{room.room_id}（{room.seats} 座）")
    try:
        activity = load_activity(args.activity)
    except ValueError as exc:
        return _show_result({"活动配置": str(exc)})

    draft = build_application_draft(room, rules, activity, target_date)
    return _show_result(validate_application_draft(draft, rules, candidates), draft)


def _show_rules(rules: BookingRules) -> None:
    periods = "、".join(map(str, sorted(rules.required_periods)))
    cross_college = "是" if rules.other_colleges_attend else "否"
    print("预约规则")
    print(f"  {rules.building} · {rules.room_type} · {rules.min_seats}–{rules.max_seats} 座")
    print(f"  {WEEKDAYS[rules.weekday - 1]}第 {periods} 节 · 有其他学院师生参加：{cross_college}")


def _show_result(errors: dict[str, str], draft: ApplicationDraft | None = None) -> int:
    if draft is None:
        print("申请草稿：无")
    else:
        print("完整申请草稿")
        print(json.dumps(draft.to_dict(), ensure_ascii=False, indent=2))

    if errors:
        print("字段校验：失败")
        for field, error in errors.items():
            print(f"  - {field}：{error}")
        print("最终状态：草稿生成失败")
        return 1

    print("字段校验：通过")
    print("最终状态：草稿生成成功")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
