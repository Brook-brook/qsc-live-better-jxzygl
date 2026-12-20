"""Opt-in per-user macOS login item for the local desk. Does not change booking plans."""
import os
import plistlib
import socket
import subprocess
import sys
from pathlib import Path

LABEL = "org.qsc.live-better-jxzygl"
ROOT = Path(__file__).resolve().parents[2]


def agent(root):
    # Preserve the virtualenv path, including its python symlink.
    env = {"PYTHONPATH": str(root / "src")}
    for name in ("QSC_HOME", "PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"):
        if os.getenv(name):
            env[name] = str(Path(os.environ[name]).expanduser().resolve())
    return {
        "Label": LABEL,
        "ProgramArguments": [str(root / ".venv/bin/python"), "-m", "qsc_live_better.server", "--no-open"],
        "WorkingDirectory": str(root),
        "EnvironmentVariables": env,
        "RunAtLoad": True,
    }


def main():
    if sys.platform != "darwin":
        raise SystemExit("登录自启仅适用于 macOS。")
    os.umask(0o077)
    plist = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
    domain = f"gui/{os.getuid()}"
    target = domain + "/" + LABEL

    def launchctl(*args):
        return subprocess.run(["/bin/launchctl", *args], capture_output=True).returncode

    if sys.argv[1:] == ["--remove-background"]:
        if launchctl("print", target) == 0 and launchctl("bootout", target):
            raise SystemExit("未能停止后台工作台，请检查当前用户的登录项。")
        plist.unlink(missing_ok=True)
        print("已移除工作台登录自启。已保存的计划和资料未修改。")
        return
    if sys.argv[1:] != ["--install-background"]:
        raise SystemExit("请选择 --install-background 或 --remove-background。")
    if plist.exists() or launchctl("print", target) == 0:
        raise SystemExit("自启已安装。更新路径前请先执行 bash start.command --remove-background。")
    try:
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("127.0.0.1", 8765))
    except OSError:
        raise SystemExit("端口 8765 被占用，请先退出原工作台。") from None
    plist.parent.mkdir(parents=True, exist_ok=True)
    with plist.open("xb") as file:
        plistlib.dump(agent(ROOT), file)
    if launchctl("bootstrap", domain, str(plist)):
        plist.unlink(missing_ok=True)
        raise SystemExit("无法注册自启，请检查 macOS 登录项及项目目录权限。")
    print("已注册登录自启。请打开 http://127.0.0.1:8765/ 核对工作台和计划。")


if __name__ == "__main__":
    main()
