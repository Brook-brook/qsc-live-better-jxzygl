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
        tmp = self.enterContext(tempfile.TemporaryDirectory())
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
        import pythoncom
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "教室 预约"
            shortcut = Path(tmp) / windows.SHORTCUT
            (root / ".venv/Scripts").mkdir(parents=True)
            (root / ".venv/Scripts/pythonw.exe").touch()
            with patch.object(windows, "ROOT", root):
                windows.set_startup(shortcut, True)
                link = windows.shell_link()
                link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(shortcut))
                # Explorer can expand 8.3 aliases such as RUNNER~1 to the long path.
                self.assertTrue(Path(link.GetWorkingDirectory()).samefile(root))
                self.assertTrue(Path(link.GetPath(0)[0]).samefile(root / ".venv/Scripts/pythonw.exe"))
                self.assertIn(str(root / "windows_desk.py"), link.GetArguments())
                self.assertIn("--login", link.GetArguments())
                windows.set_startup(shortcut, False)
                self.assertFalse(shortcut.exists())

    @unittest.skipUnless(os.name == "nt", "Windows tray integration")
    def test_tray_commands(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(windows, "startup_path", return_value=Path(tmp)/windows.SHORTCUT):
            tray = windows.WindowsTray()
            icon = tray.build_icon("http://127.0.0.1:8765")
            open_desk, startup, quit_desk = icon.menu.items
            with patch("webbrowser.open") as opened:
                open_desk(icon)
                opened.assert_called_once_with("http://127.0.0.1:8765")
            with patch.object(windows, "dialog", return_value=7):
                startup(icon)
                self.assertFalse(tray.path.exists())
            quit_desk(icon)
            self.assertTrue(tray.stopping.is_set())
