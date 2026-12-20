from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

BUSINESS_TIMEZONE = ZoneInfo("Asia/Shanghai")


def get_booking_date(run_date: date) -> date:
    """将北京时间的周一运行日期映射到同一自然周的周六。"""
    if run_date.isoweekday() != 1:
        raise ValueError(f"运行日期必须是周一（收到 {run_date.isoformat()}）")
    try:
        return run_date + timedelta(days=5)
    except OverflowError as exc:
        raise ValueError("目标预约日期超出支持的日期范围") from exc


def get_local_run_date(instant: datetime) -> date:
    """将带时区的时间点换算成北京时间的运行日期。"""
    if instant.utcoffset() is None:
        raise ValueError("运行时间必须带有时区")
    return instant.astimezone(BUSINESS_TIMEZONE).date()
