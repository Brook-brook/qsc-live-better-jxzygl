import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from qsc_live_better.desk import DEFAULT, Desk, saturday, validate
from qsc_live_better.portal import Pause, Portal, check_review, trusted, JX, ONE
from qsc_live_better.schedule import BUSINESS_TIMEZONE

DAY = "2026-12-26"
MON = datetime(2026, 12, 21, 8, 0, tzinfo=BUSINESS_TIMEZONE)
PROFILE = {k: v or ("13900000000" if "phone" in k.lower() else "示例人员") for k, v in DEFAULT.items()}


class DeskTest(unittest.TestCase):
    def setUp(self):
        time = patch("qsc_live_better.desk.now", return_value=MON)
        self.clock = time.start()
        self.addCleanup(time.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.desk = Desk(Path(tmp.name))
        self.directory = Path(tmp.name)
        self.addCleanup(self.desk.db.close)
        self.portal = self.desk.portal = Mock()
        self.portal.search.return_value = {"北三 302": 45, "北三 308": 110}

    def call(self, cmd, **kw):
        return self.desk.run(cmd, {"day": DAY, **kw})

    def prepare(self, mode="live"):
        if mode != "demo":
            self.call("save", data=PROFILE)
        result = self.call(mode)
        return self.call("prepare", key=result["key"], room=result["chosen"])

    def test_monday(self):
        self.assertEqual(str(saturday(MON.date())), DAY)
        self.assertEqual(str(saturday(date(2026, 12, 20))), DAY)

    def test_saved_filters_and_route_survive_restart(self):
        from qsc_live_better.portal import VPN
        original = self.call("state")["filters"]
        self.assertEqual(original, dict(building="北三教学楼", min_seats=30, max_seats=100))
        old = self.call("demo")
        self.call("save", data=PROFILE)
        self.call("plan", plan="auto", authorize="确认每周自动提交")
        custom = dict(building="西二教学楼", min_seats=110, max_seats=110)
        self.call("filters", filters=custom)
        self.assertEqual(self.desk.state()["plan"], "off")
        self.assertTrue(self.call("prepare", key=old["key"], room=old["chosen"])["error"])
        self.assertTrue(self.call("demo", filters=original)["error"])
        self.portal.search.return_value = {"西2-201":109,"西2-202":110,"西2-203":111}
        self.portal.loan_url = VPN + "/https/example/zypt/teacher/roomLoan"
        self.assertEqual(self.call("manual")["rooms"], [{"name":"西2-202","seats":110}])
        reopened = Desk(Path(self.desk.db.execute("PRAGMA database_list").fetchone()[2]).parent)
        self.addCleanup(reopened.db.close)
        self.assertEqual(reopened.state()["filters"], custom)
        self.assertEqual(reopened.portal.rules.building, custom["building"])
        self.assertEqual(reopened.portal.loan_url, self.portal.loan_url)
        self.assertIn(custom["building"], reopened.run("demo", {"day":DAY})["chosen"])
        reopened.run("forget", {})
        self.assertEqual(reopened.state()["profile"], PROFILE)
        self.assertEqual(reopened.state()["filters"], custom)
        self.assertNotEqual(reopened.portal.loan_url, self.portal.loan_url)

    def test_invalid_filters_do_not_change_settings(self):
        original = self.call("state")["filters"]
        for invalid in [dict(min_seats=True), dict(min_seats=0), dict(max_seats=29),
                        dict(max_seats=10.5), dict(building="西"), dict(max_seats=10000)]:
            self.assertTrue(self.call("filters", filters={**original, **invalid})["error"])
        self.assertEqual(self.call("state")["filters"], original)

    def test_demo_never_calls_portal(self):
        self.assertEqual(self.prepare("demo")["preview"]["target_date"], DAY)
        self.assertFalse(self.portal.mock_calls)
        self.assertFalse(self.desk.record(DAY))

    def test_demo_tab_preserves_live_search_and_confirmations(self):
        self.call("save", data=PROFILE)
        live = self.call("live")
        self.prepare("demo")
        first = self.call("prepare", key=live["key"], room=live["chosen"])
        self.prepare("demo")
        second = self.call("advance", token=first["token"])
        self.prepare("demo")
        self.portal.submit.assert_not_called()
        self.call("submit", token=second["token"])
        self.portal.submit.assert_called_once()

    def test_failed_demo_and_stale_confirmations_cannot_resume_live_form(self):
        first = self.prepare()
        self.portal.activity.side_effect = Pause("请核对人员")
        retry = self.call("advance", token=first["token"])
        self.assertEqual(retry["action"], "resume")
        for result in (self.call("prepare", key="stale", room="301"),
                       self.call("resume", token="wrong"), self.call("demo", day="2026-12-25")):
            self.assertTrue(result["error"])
            self.assertNotIn("action", result)
            self.assertNotIn("token", result)
        self.portal.activity.side_effect = None
        self.assertEqual(self.call("resume", token=retry["token"])["action"], "submit")

    def test_capacity_checked_before_automatic_choice_and_after_profile_edit(self):
        old = self.call("demo")
        self.call("save", data=dict(PROFILE, count="60"))
        self.assertTrue(self.call("prepare", key=old["key"], room=old["chosen"])["error"])
        self.portal.search.return_value = {"北三 301": 59, "北三 302": 60}
        self.call("plan", plan="auto", authorize="确认每周自动提交")
        self.desk.tick(MON)
        self.portal.submit.assert_called_once_with(DAY, "北三 302")

    def test_no_room_large_enough(self):
        self.enable_auto()
        self.portal.search.return_value = {"北三 301": 30}
        self.call("save", data=dict(PROFILE, count="31"))
        self.call("plan", plan="auto", authorize="确认每周自动提交")
        self.desk.tick(MON)
        self.portal.prepare.assert_not_called()
        self.assertIn("不足 31 座", self.desk.state()["events"][0]["msg"])

    def test_reject_incomplete(self):
        for data in [DEFAULT, dict(PROFILE, teacherPhone="0"), dict(PROFILE, details="活动")]:
            with self.assertRaises(Pause):
                validate(data)

    def test_reject_wrong_day_or_unseen_room(self):
        result = self.call("live")
        self.assertEqual(len(result["rooms"]), 1)
        self.assertTrue(self.call("prepare", key=result["key"], room="北三 308")["error"])
        self.assertTrue(self.call("demo", day="2026-12-25")["error"])
        self.assertTrue(self.call("prepare", key=result["key"], room=result["chosen"], day="2027-01-02")["error"])

    def test_double_confirmation(self):
        first = self.prepare()
        self.portal.advance.assert_not_called()
        self.assertTrue(self.call("advance", token="bad")["error"])
        second = self.call("advance", token=first["token"])
        self.portal.submit.assert_not_called()
        self.assertEqual(second["action"], "submit")
        self.call("submit", token=second["token"])
        self.call("submit", token=second["token"])
        self.portal.submit.assert_called_once()
        self.assertTrue(self.prepare()["error"])
        self.assertEqual(self.desk.record(DAY)["state"], "已提交，待审核")

    def test_unknown_submission_locks_date(self):
        first = self.prepare()
        self.portal.advance.side_effect = TimeoutError("sensitive")
        retry = self.call("advance", token=first["token"])
        self.assertNotIn("sensitive", retry["msg"])
        self.assertEqual(retry["action"], "resume")
        second = self.call("resume", token=retry["token"])
        self.portal.advance.assert_called_once()
        self.portal.submit.side_effect = TimeoutError("sensitive")
        self.assertTrue(self.call("submit", token=second["token"])["error"])
        self.assertTrue(self.prepare()["error"])
        self.assertTrue(self.call("release", confirm="bad")["error"])
        self.call("release", confirm=DAY)
        self.assertIsNone(self.desk.record(DAY))

    def test_review_invalidates_old_submit_confirmation(self):
        first = self.prepare()
        second = self.call("advance", token=first["token"])
        self.portal.history.return_value = "审核通过"
        self.call("history")
        self.assertTrue(self.call("submit", token=second["token"]).get("error"))
        self.portal.submit.assert_not_called()
        self.assertEqual(self.desk.record(DAY)["state"], "审核通过")

    def test_resume_checks_persistent_state_before_touching_form(self):
        first = self.prepare()
        self.portal.activity.side_effect = Pause("请核对人员")
        retry = self.call("advance", token=first["token"])
        self.desk.status(DAY, "审核中")
        self.portal.activity.reset_mock()
        self.portal.activity.side_effect = None
        result = self.call("resume", token=retry["token"])
        self.assertTrue(result.get("error"))
        self.assertNotIn("token", result)
        self.portal.activity.assert_not_called()

    def test_submit_requires_matching_durable_request(self):
        first = self.prepare()
        second = self.call("advance", token=first["token"])
        with self.desk.db:
            self.desk.db.execute("UPDATE requests SET room=? WHERE day=?", ("北三 309", DAY))
        self.assertTrue(self.call("submit", token=second["token"]).get("error"))
        self.portal.submit.assert_not_called()
        self.assertEqual(self.desk.record(DAY)["state"], "待核对活动表单")

    def test_unverified_recheck_clears_success_but_keeps_lock(self):
        first = self.prepare()
        self.call("advance", token=first["token"])
        for result in ("未找到唯一记录", "状态待核对", TimeoutError()):
            with self.subTest(result=result):
                self.portal.history.side_effect = ["审核通过", result]
                self.assertIn("预约成功", self.call("history")["msg"])
                self.assertNotIn("预约成功", self.call("history")["msg"])
                self.assertEqual(self.desk.state()["records"][0]["state"], "终审状态待核对")
                self.assertTrue(self.prepare()["error"])

    def test_ambiguous_history_does_not_erase_unfinished_form(self):
        first = self.prepare()
        self.portal.activity.side_effect = Pause("请核对人员")
        self.call("advance", token=first["token"])
        self.portal.history.return_value = "未找到唯一记录"
        self.call("history")
        self.assertEqual(self.desk.record(DAY)["state"], "待核对活动表单")

    def test_conflict_scan_refuses_unreadable_or_reversed_dates(self):
        portal = Portal(self.directory, headless=True)
        portal.page = Mock()
        total = Mock()
        total.is_visible.return_value = True
        total.inner_text.return_value = "共 1 条"
        portal.page.get_by_text.return_value.all.return_value = [total]
        row = {"开始日期": DAY, "结束日期": DAY, "撤销状态": "未撤销"}
        portal.records = Mock(return_value=[row])
        for start, end in [(DAY, DAY), ("2026/12/26", "2026/12/26"),
                           ("2026-12-27", DAY), ("2026-12-32", "2026-12-32"),
                           ("2026-12-25", "2026-12-27")]:
            with self.subTest(start=start, end=end), self.assertRaises(Pause):
                row.update(开始日期=start, 结束日期=end)
                portal.check_conflicts(DAY)
        row.update(撤销状态="已撤销")
        portal.check_conflicts(DAY)
        row.update(开始日期="2026-12-25", 结束日期="2026-12-25", 撤销状态="未撤销")
        portal.check_conflicts(DAY)

    def test_disabled_and_once_a_day(self):
        self.desk.tick(MON)
        self.assertFalse(self.portal.mock_calls)
        self.call("plan", plan="live")
        self.desk.tick(MON)
        self.desk.tick(MON.replace(minute=15))
        self.portal.search.assert_called_once()
        self.portal.advance.assert_not_called()

    def test_review(self):
        first = self.prepare()
        self.call("advance", token=first["token"])
        self.call("plan", plan="live")
        self.portal.history.return_value = "审核中"
        self.desk.tick(MON.replace(hour=15))
        self.assertEqual(self.desk.record(DAY)["state"], "审核中")
        self.assertNotIn(PROFILE["phone"], str(self.desk.state()["events"]))

    def test_ambiguous_status(self):
        row = {"教室名称":"北三302", "借用事项全称":"例会", "开始日期":DAY, "结束日期":DAY,
               "借用时间":"第11-13节", "初审状态":"审核通过", "终审状态":"待审核", "撤销状态":"未撤销"}
        def check(*rows):
            return check_review(rows, DAY, "北三302", "例会")
        self.assertEqual(check(row), "审核中")
        final = dict(row, 终审状态="审核通过")
        self.assertEqual(check(final), "审核通过")
        self.assertEqual(check(dict(row, 初审状态="审核未通过")), "审核中")
        self.assertEqual(check(dict(final, 初审状态="审核未通过")), "审核通过")
        self.assertEqual(check(dict(row, 终审状态="审核未通过")), "审核未通过")
        for value in [None, "", "待审核", "审核中", "未审核通过", "提交成功", "已通过"]:
            self.assertNotEqual(check(dict(row, 终审状态=value)), "审核通过")
        self.assertEqual(check(dict(final, 撤销状态="已撤销")), "已撤销")
        self.assertNotEqual(check(final, row), "审核通过")
        self.assertNotEqual(check(dict(final, 借用时间="第6-10节")), "审核通过")

    def test_proxy_host_scope(self):
        proxy = "https://webvpn.zju.edu.cn/https/example"
        self.assertTrue(trusted(Mock(url=proxy+"/zypt/teacher/roomLoan"), JX))
        self.assertFalse(trusted(Mock(url=proxy+"/zypt/teacher/roomLoan"), ONE))
        self.assertFalse(trusted(Mock(url=proxy+"/login"), JX))
        self.assertFalse(trusted(Mock(url=JX+".example.org"), JX))

    def enable_auto(self):
        self.call("save", data=PROFILE)
        self.call("plan", plan="auto", authorize="确认每周自动提交")

    def test_wake_at_15_and_review_three_hours_after_finish_even_after_restart(self):
        self.enable_auto()
        wake = MON.replace(hour=15)
        end = wake + timedelta(minutes=2)
        self.clock.return_value = wake
        self.portal.submit.side_effect = lambda *_: setattr(self.clock, "return_value", end)
        self.desk.tick(wake.astimezone(timezone.utc))
        self.portal.submit.assert_called_once()
        self.portal.history.assert_not_called()
        due = end + timedelta(hours=3)
        self.assertEqual(self.desk.state()["records"][0]["due"], due.timestamp())
        self.assertNotIn("预约成功", str(self.desk.state()["events"]))
        self.desk.db.close()
        reopened = Desk(self.directory)
        self.addCleanup(reopened.db.close)
        reopened.portal = self.portal
        reopened.tick(due - timedelta(seconds=1))
        self.portal.history.assert_not_called()
        self.portal.history.return_value = "审核通过"
        reopened.tick(due)
        reopened.tick(due + timedelta(hours=1))
        self.portal.history.assert_called_once_with(DAY, "北三 302", PROFILE["title"])
        self.portal.submit.assert_called_once()
        self.assertIn("预约成功", reopened.state()["events"][0]["msg"])
        self.assertIsNone(reopened.state()["records"][0]["due"])

    def test_late_check_crosses_midnight_and_handles_missing_receipt(self):
        self.enable_auto()
        self.portal.submit.side_effect = TimeoutError()
        self.portal.history.return_value = "审核中"
        wake = MON.replace(hour=23, minute=59)
        self.desk.tick(wake)
        self.assertEqual(self.desk.record(DAY)["state"], "待核实提交结果")
        self.desk.tick(wake + timedelta(hours=2))
        self.portal.history.assert_not_called()
        self.desk.tick(wake + timedelta(hours=8))
        self.desk.tick(wake + timedelta(hours=9))
        self.portal.history.assert_called_once()
        self.portal.submit.assert_called_once()
        self.assertEqual(self.desk.record(DAY)["state"], "审核中")
        self.assertNotIn("预约成功", str(self.desk.state()["events"]))

    def test_on_time_submission_retains_15_review(self):
        self.enable_auto()
        self.portal.history.return_value = "审核未通过"
        self.desk.tick(MON - timedelta(seconds=1))
        self.portal.submit.assert_not_called()
        self.desk.tick(MON.replace(second=40))
        self.desk.tick(MON.replace(hour=11, minute=1))
        self.portal.history.assert_not_called()
        self.desk.tick(MON.replace(hour=15))
        self.desk.tick(MON.replace(hour=16))
        self.portal.submit.assert_called_once()
        self.portal.history.assert_called_once()
        self.assertEqual(self.desk.record(DAY)["state"], "审核未通过")

    def test_morning_catchup_does_not_repeat_at_15(self):
        self.enable_auto()
        self.portal.history.return_value = "未找到唯一记录"
        self.desk.tick(MON.replace(hour=10))
        self.desk.tick(MON.replace(hour=13))
        self.desk.tick(MON.replace(hour=15))
        self.portal.submit.assert_called_once()
        self.portal.history.assert_called_once()
        self.assertNotIn("预约成功", str(self.desk.state()["events"]))

    def test_no_tuesday_submission_and_no_offline_school_action(self):
        self.enable_auto()
        self.desk.tick(MON + timedelta(days=1))
        self.assertFalse(self.portal.mock_calls)
        self.call("plan", plan="demo")
        self.desk.tick(MON.replace(hour=15))
        self.assertFalse(self.portal.mock_calls)

    def test_disabled_or_released_request_skips_delayed_check(self):
        self.enable_auto()
        self.desk.tick(MON.replace(hour=15))
        self.call("plan", plan="off")
        self.desk.tick(MON.replace(hour=18))
        self.call("release", confirm=DAY)
        self.call("plan", plan="live")
        self.desk.tick(MON.replace(hour=19))
        self.portal.history.assert_not_called()
        self.portal.submit.assert_called_once()

    def test_conflict_during_catchup_does_not_create_review(self):
        self.enable_auto()
        self.portal.check_conflicts.side_effect = Pause("同日已有申请")
        for hour in (15, 18, 23):
            self.desk.tick(MON.replace(hour=hour))
        self.portal.check_conflicts.assert_called_once()
        self.portal.submit.assert_not_called()
        self.portal.history.assert_not_called()

    def test_automatic_requires_authorization(self):
        self.call("save", data=PROFILE)
        self.assertTrue(self.call("plan", plan="auto")["error"])
        self.desk.tick(MON)
        self.portal.submit.assert_not_called()
        self.call("plan", plan="auto", authorize="确认每周自动提交")
        self.desk.tick(MON)
        self.desk.tick(MON)
        self.portal.check_conflicts.assert_called_once_with(DAY)
        self.portal.verify_activity.assert_called_once()
        self.portal.submit.assert_called_once_with(DAY, "北三 302")
        self.call("save", data=PROFILE)
        self.assertEqual(self.desk.state()["plan"], "off")

    def test_conflict_stops_before_preparing(self):
        self.call("save", data=PROFILE)
        self.call("plan", plan="auto", authorize="确认每周自动提交")
        self.portal.check_conflicts.side_effect = Pause("同日已有申请")
        self.desk.tick(MON)
        self.portal.prepare.assert_not_called()

    def test_automatic_fails_closed(self):
        self.call("save", data=PROFILE)
        self.call("plan", plan="auto", authorize="确认每周自动提交")
        self.portal.verify_activity.side_effect = Pause("信息不符")
        self.desk.tick(MON)
        self.portal.submit.assert_not_called()
        self.assertIsNotNone(self.desk.record(DAY))

    def test_resume_after_restart_without_new_booking(self):
        address = "https://one.zju.edu.cn/infoplus/form/123/render?theme=standard"
        self.assertTrue(self.call("reopen", address=address)["error"])
        first = self.prepare()
        self.portal.activity.side_effect = TimeoutError()
        self.call("advance", token=first["token"])
        self.desk.pending = None
        self.portal.activity.side_effect = None
        restored = self.call("reopen", address=address)
        self.assertEqual(restored["action"], "resume")
        second = self.call("resume", token=restored["token"])
        self.assertEqual(second["action"], "submit")
        self.portal.advance.assert_called_once()
        self.portal.submit.assert_not_called()
