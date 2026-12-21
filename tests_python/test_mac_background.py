import plistlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from qsc_live_better import mac_background as mac


class MacBackgroundTests(unittest.TestCase):
    def test_login_agent_uses_project_venv_without_changing_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "test project"
            agent = plistlib.loads(plistlib.dumps(mac.agent(root)))
            self.assertEqual(agent["ProgramArguments"], [
                str(root / ".venv/bin/python"), "-m", "qsc_live_better.server", "--no-open"])
            self.assertTrue(agent["RunAtLoad"])
            self.assertEqual(agent["WorkingDirectory"], str(root))
            self.assertEqual(agent["EnvironmentVariables"]["PYTHONPATH"], str(root / "src"))

    @patch.object(mac.os, "getuid", new=lambda: 501, create=True)
    @patch.object(mac.sys, "platform", "darwin")
    @patch.object(mac.socket, "socket")
    @patch.object(mac.subprocess, "run")
    def test_install_and_uninstall_only_desk_agent(self, run, socket):
        with tempfile.TemporaryDirectory() as tmp, patch.object(mac.Path, "home", return_value=Path(tmp)):
            plist = Path(tmp) / "Library/LaunchAgents" / (mac.LABEL + ".plist")
            with patch.object(mac.sys, "argv", ["script", "--install-background"]):
                run.side_effect = [unittest.mock.Mock(returncode=i) for i in (1, 0)]
                mac.main()
                self.assertTrue(plist.exists())
                self.assertEqual(run.call_args.args[0][1], "bootstrap")
                with self.assertRaises(SystemExit):
                    mac.main()
            with patch.object(mac.sys, "argv", ["script", "--remove-background"]):
                run.side_effect = [unittest.mock.Mock(returncode=0) for _ in range(2)]
                mac.main()
                self.assertEqual(run.call_args.args[0][1], "bootout")
                self.assertFalse(plist.exists())
