"""Loopback only. HTTP and the scheduler use a single event loop and browser."""
import argparse
import getpass
import json
import os
import socket
import subprocess
import time
import webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer

from .desk import Desk, ROOT, now
from .portal import SERVICE

WEB = ROOT / "src/qsc_live_better/web"
ASSETS = {"/": ("index.html", "text/html"), "/desk.css": ("desk.css", "text/css"),
          "/desk.js": ("desk.js", "text/javascript")}


class DeskServer(HTTPServer):
    def server_bind(self):
        if os.name == "nt":
            # A second instance must not share the first instance's listening port.
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(4)

    def reply(self, status, data=b"", mime="text/plain"):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") != self.server.address or self.path not in ASSETS:
            return self.reply(404)
        name, mime = ASSETS[self.path]
        self.reply(200, (WEB / name).read_bytes(), mime)

    def do_POST(self):
        if (self.headers.get("Host") != self.server.address or self.path != "/api"
                or self.headers.get("Origin") != "http://" + self.server.address
                or self.headers.get("Content-Type") != "application/json"):
            return self.reply(403)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 16384:
                return self.reply(400)
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict) or not isinstance(body.get("cmd"), str):
                return self.reply(400)
        except ValueError:
            return self.reply(400)
        result = self.server.desk.run(body["cmd"], body)
        self.reply(200, json.dumps(result, ensure_ascii=False).encode(), "application/json")


def data_directory(root, home):
    """Keep state across ZIP upgrades. Never merge two different booking histories."""
    if os.getenv("QSC_HOME"):
        return Path(os.environ["QSC_HOME"]).expanduser().resolve()
    old, target = root / ".qsc", home / ".qsc-live-better"
    if (old / "desk.sqlite").exists() or (old / "profile").exists():
        if old.is_symlink() or target.exists() or target.is_symlink():
            raise SystemExit("检测到旧资料和独立目录或链接。请用 QSC_HOME 指定要使用的资料目录，避免混用申请记录。")
        if os.path.lexists(old / "profile/SingletonLock"):
            raise SystemExit("旧浏览器资料仍被占用，请先退出旧工作台及其学校窗口。")
        try:
            old.rename(target)
        except OSError:
            raise SystemExit("未能迁移 .qsc。请先退出旧版，使用 QSC_HOME 指向原 .qsc 目录。") from None
        print("已将原 .qsc 资料移至", target, flush=True)
    return target


def go_login(desk):
    credentials = [input("浙大账号："), getpass.getpass("密码（仅本次登录使用）：")]
    try:
        binary = ROOT / ".qsc/login"
        if not binary.exists():
            binary = desk.portal.directory / "login"
        process = subprocess.run([binary], input=json.dumps(credentials), text=True,
                                 capture_output=True, timeout=30, check=True)
        address = json.loads(process.stdout.splitlines()[-1])
        if not address.startswith(SERVICE + "&ticket=ST-"):
            raise ValueError()
        desk.portal.open(address)
        print("已打开学校窗口，请核对登录结果。")
    except Exception:
        print("Go 登录未完成。请使用控制台中的学校网页登录。")


def main(argv=None, *, tray=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--go-login", action="store_true")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    os.umask(0o077)
    with DeskServer(("127.0.0.1", args.port), Handler) as server:
        server.address = f"127.0.0.1:{server.server_port}"
        desk = server.desk = Desk(data_directory(ROOT, Path.home()), args.headless)
        server.timeout = 1
        url = "http://" + server.address
        print("求是潮 · 教室预约  " + url + "  /  Ctrl+C 退出", flush=True)
        try:
            if tray:
                tray.start(url)
                desk.notify_user = tray.notify
            if args.go_login:
                go_login(desk)
            if not args.no_open and not args.headless:
                webbrowser.open(url)
            due = 0
            while not tray or not tray.stopping.is_set():
                # Wall time advances across sleep. Check immediately on startup/wake.
                if time.time() >= due:
                    desk.portal.checkpoint()
                    desk.tick(now())
                    due = time.time() + 20
                server.handle_request()
        except KeyboardInterrupt:
            pass
        finally:
            if tray:
                tray.stop()
            desk.portal.close()
            desk.db.close()


if __name__ == "__main__":
    main()
