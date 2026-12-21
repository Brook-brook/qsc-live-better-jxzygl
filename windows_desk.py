"""Windows desktop entry point. Login startup is opt-in from the tray menu."""
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import threading
import webbrowser

ROOT = Path(__file__).resolve().parent
TITLE = "求是潮 · 教室预约"
SHORTCUT = "QSC Classroom Desk.lnk"


def dialog(text, flags=0x10):
    return ctypes.windll.user32.MessageBoxW(None, text, TITLE, flags)


def startup_path():
    from win32com.shell import shell, shellcon
    return Path(shell.SHGetFolderPath(0, shellcon.CSIDL_STARTUP, None, 0)) / SHORTCUT


def shell_link():
    import pythoncom
    from win32com.shell import shell
    return pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None,
                                      pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)


def set_startup(path, enabled):
    import pythoncom
    if not enabled:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    shortcut = shell_link()
    shortcut.SetPath(str(ROOT / ".venv" / "Scripts" / "pythonw.exe"))
    shortcut.SetArguments(subprocess.list2cmdline(["-X", "utf8", str(ROOT / "windows_desk.py"), "--login"]))
    shortcut.SetWorkingDirectory(str(ROOT))
    shortcut.SetDescription(TITLE)
    shortcut.QueryInterface(pythoncom.IID_IPersistFile).Save(str(path), 1)


def make_icon():
    from PIL import Image, ImageDraw
    image = Image.new("RGBA", (64, 64))
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle((0, 0, 63, 63), radius=16, fill="#136657")
    for y in (25, 41):
        pen.line([(10, y+3), (21, y-4), (32, y+2), (43, y-4), (54, y+2)],
                 fill="#bdf4c9", width=5, joint="curve")
    return image


class WindowsTray:
    def __init__(self):
        self.stopping = threading.Event()
        self.icon = None
        self.path = startup_path()

    def toggle(self):
        import pythoncom
        pythoncom.CoInitialize()
        try:
            enable = not self.path.exists()
            if enable and dialog("允许工作台在登录 Windows 时启动？已授权的每周计划可能在登录时补跑。", 0x24) != 6:
                return
            set_startup(self.path, enable)
            self.notify("已启用登录自启" if enable else "已关闭登录自启，本次仍在运行")
        except Exception:
            dialog("无法修改当前用户的启动文件夹。请检查文件夹权限。")
        finally:
            pythoncom.CoUninitialize()

    def build_icon(self, url):
        import pystray
        return pystray.Icon("QSCDesk", make_icon(), TITLE, menu=pystray.Menu(
            pystray.MenuItem("打开工作台", lambda: webbrowser.open(url), default=True),
            pystray.MenuItem("登录时自动启动", lambda: self.toggle(), checked=lambda item: self.path.exists()),
            pystray.MenuItem("退出工作台", lambda: self.stopping.set()),
        ))

    def start(self, url):
        self.icon = self.build_icon(url)
        # The browser, scheduler and SQLite stay on the main thread.
        ready = threading.Event()

        def setup(icon):
            icon.visible = True
            ready.set()

        threading.Thread(target=self.icon.run, args=(setup,), daemon=True).start()
        if not ready.wait(10):
            raise RuntimeError("tray unavailable")

    def notify(self, text):
        try:
            self.icon.notify(text, TITLE)
        except Exception:
            # Notifications are optional. The authoritative result is in the desk log.
            pass

    def stop(self):
        if self.icon:
            self.icon.stop()


def main():
    if os.name != "nt":
        raise SystemExit("Windows only")
    sys.path.insert(0, str(ROOT / "src"))
    if sys.argv[1:] == ["--check"]:
        from playwright.sync_api import sync_playwright
        from qsc_live_better.desk import now
        print("Beijing:", now())
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"))
            browser.close()
        print("Windows setup OK")
        return
    try:
        from qsc_live_better import server
        server.main(["--no-open"] if "--login" in sys.argv else [], tray=WindowsTray())
    except OSError as exc:
        if exc.winerror in (10048, 10013):
            dialog("端口 8765 已被占用。若工作台已启动，请双击任务栏托盘中的绿色图标。")
        else:
            dialog("启动失败，请检查本机资料目录和项目文件夹的权限。")
    except SystemExit as exc:
        if exc.code:
            dialog(str(exc))
    except Exception as exc:
        dialog(f"工作台启动失败（{type(exc).__name__}）。请在项目文件夹运行 start.cmd --check 检查安装。")


if __name__ == "__main__":
    main()
