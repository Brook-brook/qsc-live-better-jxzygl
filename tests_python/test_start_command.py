"""Exercise the shell startup path without making downloads or running a booking."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "start.command"


@unittest.skipUnless(os.name == "posix", "Bash launcher")
class StartupTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "test project"
        exe = self.root / ".venv/bin/python"
        exe.parent.mkdir(parents=True)
        shutil.copy(SCRIPT, self.root)
        exe.write_text("""#!/bin/bash
case "$1" in
  -c|-) exit 1 ;;
  -m) echo "$*|$HTTPS_PROXY|$PIP_PROXY|$all_proxy|$NO_PROXY|$PIP_CONFIG_FILE" >> calls ;;
esac
[ "$2" != "$FAIL_COMPONENT" ]
""")
        exe.chmod(0o700)

    def launch(self, *args, fail=""):
        env = dict(os.environ, HTTPS_PROXY="http://127.0.0.1:7890", PIP_PROXY="pip-proxy",
                   all_proxy="proxy", NO_PROXY="localhost", PIP_CONFIG_FILE="custom",
                   PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH="", FAIL_COMPONENT=fail)
        result = subprocess.run(["bash", self.root / "start.command", *args],
                                capture_output=True, text=True, env=env, timeout=15)
        return result, (self.root / "calls").read_text().splitlines()

    def test_direct_install_only_affects_downloads(self):
        result, calls = self.launch("--direct-install", "--no-open")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("正在直连安装 Playwright（", result.stdout)
        self.assertIn("正在直连安装 Chromium（", result.stdout)
        self.assertEqual(len(calls), 3)
        self.assertTrue(calls[0].startswith("-m pip install"))
        self.assertTrue(calls[1].startswith("-m playwright install chromium"))
        for call in calls[:2]:
            self.assertTrue(call.endswith("||||*|/dev/null"))
        self.assertEqual(calls[2], "-m qsc_live_better.server --no-open|http://127.0.0.1:7890|pip-proxy|proxy|localhost|custom")

    def test_proxy_preserved_and_failure_stops_startup(self):
        for component in ("pip", "playwright"):
            with self.subTest(component=component):
                (self.root / "calls").unlink(missing_ok=True)
                result, calls = self.launch(fail=component)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("--direct-install", result.stderr)
                self.assertTrue(all("127.0.0.1:7890" in line for line in calls))
                self.assertTrue(calls[-1].startswith("-m " + component + " install"))
                self.assertNotIn("qsc_live_better.server", "".join(calls))
