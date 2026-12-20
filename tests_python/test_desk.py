import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import Mock, patch

from qsc_live_better.desk import DEFAULT, Desk, saturday, validate
from qsc_live_better.portal import Pause, check_review, trusted, JX, ONE
from qsc_live_better.schedule import BUSINESS_TIMEZONE

DAY = "2026-12-26"
MON = datetime(2026, 12, 21, 8, 0, tzinfo=BUSINESS_TIMEZONE)
PROFILE = {k: v or ("13900000000" if "phone" in k.lower() else "示例人员") for k, v in DEFAULT.items()}


class DeskTest(unittest.TestCase):
    def setUp(self):
        time = patch("qsc_live_better.desk.now", return_value=MON)
        time.start()
        self.addCleanup(time.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.desk = Desk(Path(tmp.name))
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

    def test_demo_never_calls_portal(self):
        self.assertEqual(self.prepare("demo")["preview"]["target_date"], DAY)
        self.assertFalse(self.portal.mock_calls)
        self.assertFalse(self.desk.record(DAY))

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
        self.assertEqual(check(dict(final, 撤销状态="已撤销")), "已撤销")
        self.assertNotEqual(check(final, row), "审核通过")
        self.assertNotEqual(check(dict(final, 借用时间="第6-10节")), "审核通过")

    def test_proxy_host_scope(self):
        proxy = "https://webvpn.zju.edu.cn/https/example"
        self.assertTrue(trusted(Mock(url=proxy+"/zypt/teacher/roomLoan"), JX))
        self.assertFalse(trusted(Mock(url=proxy+"/zypt/teacher/roomLoan"), ONE))
        self.assertFalse(trusted(Mock(url=proxy+"/login"), JX))
        self.assertFalse(trusted(Mock(url=JX+".example.org"), JX))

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
