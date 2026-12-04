import subprocess
import sys
import unittest
from datetime import UTC, date, datetime
from pathlib import Path

from qsc_live_better.schedule import get_booking_date, get_local_run_date

ROOT = Path(__file__).resolve().parents[1]


class ScheduleTests(unittest.TestCase):
    def test_mondays_map_to_same_week_saturdays(self):
        for monday, saturday in (
            ("2026-12-07", "2026-12-12"),
            ("2026-12-14", "2026-12-19"),
            ("2026-12-28", "2027-01-02"),
            ("2024-02-26", "2024-03-02"),
            ("2024-02-19", "2024-02-24"),
        ):
            with self.subTest(run_date=monday):
                self.assertEqual(get_booking_date(date.fromisoformat(monday)).isoformat(), saturday)

    def test_rejects_other_weekdays(self):
        for day in (8, 9, 10, 11, 12, 13):
            with self.subTest(day=day):
                with self.assertRaisesRegex(ValueError, "运行日期必须是周一"):
                    get_booking_date(date(2026, 12, day))

    def test_rejects_monday_when_target_would_exceed_date_range(self):
        with self.assertRaisesRegex(ValueError, "超出支持的日期范围"):
            get_booking_date(date(9999, 12, 27))

    def test_convert_to_shanghai_date_before_calculating(self):
        instant = datetime(2026, 12, 6, 16, tzinfo=UTC)
        local_date = get_local_run_date(instant)
        self.assertEqual(instant.date(), date(2026, 12, 6))
        self.assertEqual(local_date, date(2026, 12, 7))
        self.assertEqual(get_booking_date(local_date), date(2026, 12, 12))

    def test_morning_booking_and_afternoon_review_use_same_date(self):
        for utc_hour in (0, 7):
            with self.subTest(utc_hour=utc_hour):
                instant = datetime(2026, 12, 7, utc_hour, tzinfo=UTC)
                self.assertEqual(get_booking_date(get_local_run_date(instant)), date(2026, 12, 12))

    def test_rejects_timestamp_without_timezone(self):
        with self.assertRaisesRegex(ValueError, "运行时间必须带有时区"):
            get_local_run_date(datetime(2026, 12, 7, 8))


class ScheduleCommandTests(unittest.TestCase):
    def run_dry_run(self, *arguments):
        return subprocess.run(
            [sys.executable, "-m", "qsc_live_better", "dry-run", "--seed", "42", *arguments],
            cwd=ROOT,
            capture_output=True,
            encoding="utf-8",
        )

    def test_each_date_option_runs_the_same_dry_run(self):
        direct = self.run_dry_run("--date", "2026-12-12")
        calculated = self.run_dry_run("--run-date", "2026-12-07")

        for result in (direct, calculated):
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("预约日期：2026-12-12", result.stdout)
            self.assertIn("最终状态：草稿生成成功", result.stdout)

        run_date_line = "运行日期：2026-12-07（Asia/Shanghai）\n"
        self.assertIn(run_date_line, calculated.stdout)
        self.assertEqual(calculated.stdout.replace(run_date_line, ""), direct.stdout)

    def test_date_options_are_mutually_exclusive(self):
        result = self.run_dry_run("--run-date", "2026-12-07", "--date", "2026-12-12")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--run-date", result.stderr)
        self.assertIn("--date", result.stderr)

    def test_a_date_option_is_required(self):
        result = self.run_dry_run()
        self.assertEqual(result.returncode, 2)
        self.assertIn("--run-date", result.stderr)
        self.assertIn("--date", result.stderr)

    def test_invalid_date_formats_and_calendar_dates(self):
        for flag, field in (("--date", "target_date"), ("--run-date", "run_date")):
            for value in ("20261207", "2026-02-30"):
                with self.subTest(flag=flag, value=value):
                    result = self.run_dry_run(flag, value)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(f"{field}：请输入有效日期，格式为 YYYY-MM-DD", result.stdout)

    def test_non_monday_run_date_reports_clear_error(self):
        result = self.run_dry_run("--run-date", "2026-12-08")
        self.assertEqual(result.returncode, 1)
        self.assertIn("run_date：运行日期必须是周一", result.stdout)
