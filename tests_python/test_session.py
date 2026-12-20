import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from qsc_live_better.server import data_directory
from qsc_live_better.session import remember, restore


class SessionTest(unittest.TestCase):
    def test_one_time_migration(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"QSC_HOME": ""}):
            home = Path(tmp)
            root = home / "download"
            (root / ".qsc").mkdir(parents=True)
            (root / ".qsc/desk.sqlite").write_text("example")
            location = data_directory(root, home)
            self.assertEqual((location / "desk.sqlite").read_text(), "example")
            self.assertEqual(data_directory(home / "other", home), location)
            (root / ".qsc/profile").mkdir(parents=True)
            with self.assertRaises(SystemExit):
                data_directory(root, home)
            self.assertTrue((root / ".qsc/profile").exists())

    def test_only_missing_session_cookies(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = Mock()
            c = dict(name="example", domain="webvpn.zju.edu.cn", path="/", expires=-1, value="test")
            ctx.cookies.return_value = [c, dict(c, expires=1234567890, name="persistent"),
                                        dict(c, domain="webvpn.zju.edu.cn.example"),
                                        dict(c, domain="unrelated.zju.edu.cn")]
            remember(ctx, Path(tmp))
            ctx.cookies.return_value = [dict(c, value="new")]
            restore(ctx, Path(tmp))
            ctx.add_cookies.assert_not_called()
            ctx.cookies.return_value = []
            restore(ctx, Path(tmp))
            ctx.add_cookies.assert_called_once_with([c])
