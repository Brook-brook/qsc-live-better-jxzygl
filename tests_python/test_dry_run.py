import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


class DryRunCommandTests(unittest.TestCase):
    def run_command(self, date, *options):
        return subprocess.run(
            [sys.executable, "-m", "qsc_live_better", "dry-run", "--date", date, *options],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    def test_success_lists_every_candidate_and_prints_a_valid_draft(self):
        result = self.run_command("2026-12-05", "--seed", "42")
        self.assertEqual(result.returncode, 0, result.stderr)
        output = result.stdout
        for line in (
            "运行模式：DRY RUN",
            "预约日期：2026-12-05",
            "预约规则",
            "全部候选教室（3 间）",
            "  - MOCK-030（30 座）",
            "  - MOCK-050（50 座）",
            "  - MOCK-100（100 座）",
            "字段校验：通过",
            "最终状态：草稿生成成功",
        ):
            self.assertIn(line, output)
        payload = output.split("完整申请草稿\n", 1)[1].split("\n字段校验", 1)[0]
        draft = json.loads(payload)
        self.assertIn(draft["room_id"], {"MOCK-030", "MOCK-050", "MOCK-100"})
        self.assertIn(f"随机选择的教室：{draft['room_id']}", output)
        self.assertEqual(draft["target_date"], "2026-12-05")
        self.assertEqual(draft["periods"], [11, 12, 13])

    def test_no_candidate_prints_failure_without_a_draft(self):
        result = self.run_command("2026-12-19")
        self.assertEqual(result.returncode, 1)
        self.assertIn("全部候选教室（0 间）", result.stdout)
        self.assertIn("随机选择的教室：无", result.stdout)
        self.assertIn("申请草稿：无", result.stdout)
        self.assertIn("room_id：没有符合预约规则的候选教室", result.stdout)
        self.assertIn("最终状态：草稿生成失败", result.stdout)

    def test_inconsistent_activity_reports_field_level_validation_error(self):
        data = json.loads((ROOT / "config" / "activity.json").read_text(encoding="utf-8"))
        data["other_colleges_attend"] = False
        data["details"] = "过短"
        with TemporaryDirectory() as directory:
            path = Path(directory) / "activity.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            result = self.run_command("2026-12-05", "--activity", str(path), "--seed", "42")
        self.assertEqual(result.returncode, 1)
        self.assertIn("字段校验：失败", result.stdout)
        self.assertIn("details：", result.stdout)
        self.assertIn("other_colleges_attend：必须与预约规则一致", result.stdout)
        self.assertIn("最终状态：草稿生成失败", result.stdout)

    def test_wrong_weekday_reports_date_error(self):
        result = self.run_command("2026-12-06")
        self.assertEqual(result.returncode, 1)
        self.assertIn("target_date：预约日期必须是周六", result.stdout)

    def test_non_iso_date_reports_format_error(self):
        result = self.run_command("20261205")
        self.assertEqual(result.returncode, 1)
        self.assertIn("target_date：请输入有效日期", result.stdout)
