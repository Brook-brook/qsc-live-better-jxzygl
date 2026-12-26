"""Run the real desk UI against a temporary database and an offline school double."""
import os
import tempfile
import threading
import unittest
from http.server import HTTPServer
from pathlib import Path
from unittest.mock import Mock

from playwright.sync_api import sync_playwright

from qsc_live_better.desk import DEFAULT, Desk
from qsc_live_better.server import Handler


class Confirmations(unittest.TestCase):
    def test_demo_cannot_interrupt_approval_or_repeat_submission(self):
        with tempfile.TemporaryDirectory() as tmp, HTTPServer(("127.0.0.1", 0), Handler) as server:
            server.address = f"127.0.0.1:{server.server_port}"
            portal = Mock()
            portal.search.return_value = {"北三 301": 30, "北三 302": 65, "北三 303": 100}
            portal.history.side_effect = ["审核中", "审核通过", "未找到唯一记录"]

            def serve():
                server.desk = Desk(Path(tmp), True)
                server.desk.portal = portal
                try:
                    server.serve_forever(poll_interval=0.05)
                finally:
                    server.desk.db.close()

            worker = threading.Thread(target=serve, daemon=True)
            worker.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"))
                    self.exercise_desk(browser, portal, server.address)
                    browser.close()
            finally:
                server.shutdown()
                worker.join()

    def exercise_desk(self, browser, portal, address):
        # Capture only the test context if requested, never the user's profile.
        video = os.getenv("QSC_TEST_VIDEO_DIR")
        size = {"width": 1280, "height": 960}
        options = dict(record_video_dir=video, record_video_size=size) if video else {}
        context = browser.new_context(viewport=size, locale="zh-CN", **options)
        self.run_flow(context, portal, address, video)
        context.close()

    def run_flow(self, context, portal, address, video):
        page = context.new_page()
        page.set_default_timeout(8000)
        url = "http://" + address
        def hold(ms=900):
            if video:
                page.wait_for_timeout(ms)

        page.goto(url)
        page.wait_for_selector("#rooms button.selected")
        hold()
        page.click("#people")
        hold()
        profile = dict(DEFAULT, leader="示例老师", organizer="示例同学", teacher="示例老师")
        for key, value in profile.items():
            if not DEFAULT[key]:
                page.fill(f'[name="{key}"]', value or "13900000000")
                hold(380)
        hold()
        page.click("#profile .primary")
        page.wait_for_selector("#work")
        self.assertTrue(page.is_hidden("#preview"))
        self.assertTrue(page.is_disabled("#prepare"))
        hold()
        page.click("#live")
        page.click("#query")
        page.wait_for_selector("#rooms button.selected")
        page.locator("#rooms button").filter(has_text="北三 302").click()
        hold()
        page.click("#prepare")
        page.wait_for_selector("#next")
        self.assertIn("下一步", page.inner_text("#next"))
        portal.advance.assert_not_called()
        hold(1500)

        other = context.new_page()
        other.goto(url)
        other.wait_for_selector("#rooms button.selected")
        other.click("#prepare")
        other.wait_for_selector("#preview")
        self.assertIn("未提交", other.inner_text("#preview"))
        other.close()
        portal.prepare.assert_called_once()
        portal.advance.assert_not_called()

        # Decline both prompts once, then accept in the isolated test only.
        for action in (portal.advance, portal.submit):
            page.once("dialog", lambda dialog: dialog.dismiss())
            page.click("#next")
            action.assert_not_called()
            page.once("dialog", lambda dialog: dialog.accept())
            page.click("#next")
            page.wait_for_selector("main:not([inert])")
            action.assert_called_once()
            hold(1400)
        self.assertTrue(page.is_hidden("#next"))
        page.click("#logs")
        page.wait_for_selector("#records button")
        record = page.locator("#records")
        self.assertIn("已提交，待审核", record.inner_text())
        self.assertNotIn("预约成功", record.inner_text())
        hold()
        for label in ("审核中", "终审通过 · 预约成功"):
            page.get_by_role("button", name="查询审核").click()
            record.get_by_text(label, exact=False).first.wait_for()
            hold(1300)
        page.get_by_role("button", name="查询审核").click()
        record.get_by_text("终审状态待核对", exact=False).first.wait_for()
        self.assertNotIn("预约成功", record.inner_text())
        self.assertIn("解除本机防重锁", record.inner_text())
        portal.submit.assert_called_once()
        self.assertNotIn("13900000000", page.inner_text("#events"))
