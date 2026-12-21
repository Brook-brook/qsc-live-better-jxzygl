"""Local session state for the desk's own Chromium context only."""
import json
import os
from tempfile import NamedTemporaryFile

# Chromium already manages persistent cookies and origin storage.
DOMAINS = {"zjuam.zju.edu.cn", "webvpn.zju.edu.cn", "jxzygl.zju.edu.cn",
           "one.zju.edu.cn", ".zju.edu.cn"}


def eligible(cookie):
    domain = cookie.get("domain", "")
    return (cookie.get("expires") == -1 and not cookie.get("partitionKey")
            and (domain in DOMAINS or domain.removeprefix(".") in DOMAINS))


def key(cookie):
    return cookie["domain"], cookie["path"], cookie["name"]


def snapshot(profile):
    return profile / ("desk-session.dpapi" if os.name == "nt" else "desk-session.json")


def read_snapshot(target):
    data = target.read_bytes()
    if os.name == "nt":
        import win32crypt
        _, data = win32crypt.CryptUnprotectData(data, None, None, None, 1)
    return data


def remember(ctx, profile):
    target = snapshot(profile)
    cookies = [c for c in ctx.cookies() if eligible(c)]
    if not cookies:
        target.unlink(missing_ok=True)
        return
    data = json.dumps(cookies).encode("utf-8")
    if target.exists():
        try:
            if read_snapshot(target) == data:
                return
        except Exception:
            # A corrupt or foreign snapshot must not prevent a fresh login.
            pass
    if os.name == "nt":
        import win32crypt
        data = win32crypt.CryptProtectData(data, "QSC desk", None, None, None, 1)
    with NamedTemporaryFile("wb", dir=profile, delete=False) as f:
        try:
            f.write(data)
            f.close()
            os.replace(f.name, target)
        finally:
            if os.path.exists(f.name):
                os.unlink(f.name)


def restore(ctx, profile):
    target = snapshot(profile)
    if not target.exists():
        return
    existing = {key(c) for c in ctx.cookies()}
    cookies = json.loads(read_snapshot(target))
    missing = [c for c in cookies if eligible(c) and key(c) not in existing]
    if missing:
        ctx.add_cookies(missing)
