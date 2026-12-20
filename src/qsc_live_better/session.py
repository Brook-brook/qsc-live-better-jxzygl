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


def remember(ctx, profile):
    target = profile / "desk-session.json"
    cookies = [c for c in ctx.cookies() if eligible(c)]
    if not cookies:
        target.unlink(missing_ok=True)
        return
    data = json.dumps(cookies)
    if target.exists() and target.read_text() == data:
        return
    with NamedTemporaryFile("w", dir=profile, delete=False) as f:
        try:
            f.write(data)
            f.close()
            os.replace(f.name, target)
        finally:
            if os.path.exists(f.name):
                os.unlink(f.name)


def restore(ctx, profile):
    target = profile / "desk-session.json"
    if not target.exists():
        return
    existing = {key(c) for c in ctx.cookies()}
    cookies = json.loads(target.read_text())
    missing = [c for c in cookies if eligible(c) and key(c) not in existing]
    if missing:
        ctx.add_cookies(missing)
