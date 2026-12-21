import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import windows_desk as windows
from qsc_live_better.desk import Desk
from qsc_live_better.server import main


class TestDesktop(unittest.TestCase):
    def test_approval_notification_only_for_final_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            desk = Desk(Path(tmp))
            self.addCleanup(desk.db.close)
            notices = []
            desk.notify_user = notices.append
            desk.notify("收到提交回执，请稍后查询终审状态")
            desk.notify("终审待定，请稍后查询")
            desk.notify("终审未通过")
            self.assertNotIn("预约成功", "".join(notices))
            desk.notify("终审状态为审核通过，预约成功")
            self.assertIn("预约成功", notices[-1])

    def test_tray_exit_without_opening_browser(self):
        calls = []

        class Tray:
            stopping = threading.Event()

            def start(self, url):
                calls.append(url)
                self.stopping.set()

            def stop(self):
                calls.append("stop")

            def notify(self, text):
                calls.append(text)

        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"QSC_HOME": tmp}), \
                patch("webbrowser.open") as opened:
            main(["--no-open", "--port", "0"], tray=Tray())
            self.assertTrue(calls[0].startswith("http://127.0.0.1:"))
            self.assertEqual(calls[1:], ["stop"])
            opened.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows shortcut integration")
    def test_shortcut_in_temp_directory_only(self):
        from win32com.client import Dispatch
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "教室 预约"
            shortcut = Path(tmp) / windows.SHORTCUT
            root.mkdir()
            with patch.object(windows, "ROOT", root):
                windows.set_startup(shortcut, True)
                link = Dispatch("WScript.Shell").CreateShortcut(str(shortcut))
                self.assertEqual(Path(link.WorkingDirectory), root)
                self.assertEqual(Path(link.TargetPath), root / ".venv/Scripts/pythonw.exe")
                self.assertIn(str(root / "windows_desk.py"), link.Arguments)
                self.assertIn("--login", link.Arguments)
                windows.set_startup(shortcut, False)
                self.assertFalse(shortcut.exists())
