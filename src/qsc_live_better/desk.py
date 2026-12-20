"""Single-user desk. Server serializes commands. SQLite reservations survive restarts."""
import json
import re
import secrets
import sqlite3
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from .application import build_application_draft, validate_application_draft
from .config import load_booking_rules
from .models import ActivityInfo, Room
from .portal import Pause, Portal, ROLES, VPN
from .room_filter import choose_room, filter_rooms
from .schedule import BUSINESS_TIMEZONE, get_booking_date

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = {
    "title": "产品研发中心例会", "details": "求是潮产品研发中心每周开展例会内训，申请教室借用",
    "phone": "", "count": "15", "college": "计算机科学与技术学院",
    "leader": "", "leaderDept": "党委学生工作部", "leaderPhone": "",
    "organizer": "", "organizerDept": "地球科学学院", "organizerPhone": "",
    "teacher": "", "teacherDept": "党委学生工作部", "teacherPhone": "",
}


def now():
    return datetime.now(BUSINESS_TIMEZONE)


def saturday(today):
    return today + timedelta(days=(5 - today.weekday()) % 7)


def validate(data):
    if set(data) != set(DEFAULT) or any(not isinstance(v, str) or not v.strip()
                                        or len(v) > 300 for v in data.values()):
        raise Pause("请填写完整活动信息，每项不超过 300 字。")
    for key in ["phone"] + [r[0]+"Phone" for r in ROLES]:
        if not re.fullmatch("1[3-9][0-9]{9}", data[key]):
            raise Pause("请检查四处手机号码，需为 11 位大陆手机号。")
    if not re.fullmatch("[1-9][0-9]?", data["count"]) or len(data["details"].strip()) < 20:
        raise Pause("参与人数应为 1–99，详细理由至少 20 字。")


class Desk:
    def __init__(self, directory, headless=False):
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.db = sqlite3.connect(directory / "desk.sqlite")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, at TEXT, msg TEXT);
        CREATE TABLE IF NOT EXISTS jobs(k TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS requests(day TEXT PRIMARY KEY, room TEXT, title TEXT, state TEXT);
        """)
        self.portal = Portal(directory, headless)
        self.rules = load_booking_rules(ROOT / "config/default.json")
        self.search = None
        self.pending = None

    def get(self, k, default=None):
        row = self.db.execute("SELECT v FROM settings WHERE k=?", (k,)).fetchone()
        return json.loads(row[0]) if row else default

    def save(self, k, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (k, json.dumps(value)))

    def log(self, msg):
        with self.db:
            self.db.execute("INSERT INTO events(at,msg) VALUES(?,?)", (now().strftime("%m/%d %H:%M"), msg))
            self.db.execute("DELETE FROM events WHERE id <= (SELECT max(id)-100 FROM events)")

    def state(self):
        return dict(today=str(now().date()), day=str(saturday(now().date())),
                    profile=self.get("profile", DEFAULT), plan=self.get("plan", "off"),
                    events=[dict(r) for r in self.db.execute("SELECT * FROM events ORDER BY id DESC LIMIT 16")],
                    records=[dict(r) for r in self.db.execute("SELECT * FROM requests ORDER BY day DESC LIMIT 12")])

    def find(self, day, mode):
        self.search = self.pending = None
        demo = mode == "demo"
        rows = {"演练 · 北三 301": 30, "演练 · 北三 305": 50, "演练 · 北三 312": 100,
                "演练 · 北三 319": 120} if demo else self.portal.search(str(day), mode == "manual")
        rules = self.rules
        candidates = filter_rooms(
            (Room(k, rules.building, rules.room_type, n, {day: rules.required_periods})
             for k, n in rows.items()), rules, day)
        selected = choose_room(candidates)
        key = secrets.token_hex(16)
        self.search = (key, day, candidates, demo, time.monotonic())
        return dict(key=key, rooms=[dict(name=r.room_id, seats=r.seats) for r in candidates],
                    chosen=selected.room_id if selected else "", mode=mode,
                    msg=f"{'演练' if demo else '学校页面'} · {day} 找到 {len(candidates)} 间候选教室")

    def record(self, day):
        return self.db.execute("SELECT * FROM requests WHERE day=?", (str(day),)).fetchone()

    def status(self, day, state):
        with self.db:
            self.db.execute("UPDATE requests SET state=? WHERE day=?", (state, str(day)))

    def act(self, cmd, body):
        if cmd == "state":
            return self.state()
        if cmd == "save":
            validate(body["data"])
            self.save("profile", body["data"])
            self.pending = None
            return dict(msg="活动资料已保存在本机")
        if cmd == "clear":
            self.save("plan", "off")
            self.save("profile", DEFAULT)
            self.search = self.pending = None
            self.portal.close()
            import shutil
            profile = self.portal.directory / "profile"
            if profile.exists():
                shutil.rmtree(profile)
            return dict(msg="已删除本机登录会话与人员资料，保留防重复记录")
        if cmd == "plan":
            mode = body["plan"]
            if mode not in ("off", "demo", "live"):
                raise Pause("未知计划。")
            self.save("plan", mode)
            return dict(msg={"off": "定时任务已关闭", "demo": "已启用每周演练",
                             "live": "已启用周一查房与审核检查，提交需手动确认"}[mode])
        if cmd == "vpn":
            self.portal.open(VPN + "/")
            return dict(msg="请在新窗口登录 WebVPN 并进入教室借用页，再返回这里查询")
        if cmd == "login":
            self.portal.open()
            return dict(msg="请在独立窗口完成统一认证，然后回到此处查询")
        day = date.fromisoformat(body["day"])
        if day.isoweekday() != 6:
            raise Pause("请选择周六。")
        if cmd == "history":
            record = self.record(day)
            if not record:
                raise Pause("本机无当日申请。")
            status = self.portal.history(str(day), record["room"], record["title"])
            if status in ("审核通过", "审核未通过", "审核中", "已撤销"):
                self.status(day, status)
            return dict(msg=f"{day} · {status}")
        if cmd == "release":
            if body.get("confirm") != str(day) or not self.record(day):
                raise Pause("请核对日期。")
            with self.db:
                self.db.execute("DELETE FROM requests WHERE day=?", (str(day),))
            self.search = self.pending = None
            return dict(msg="本机防重锁已解除，未更改学校记录")
        if day < now().date():
            raise Pause("日期已过，请重新选择。")
        if cmd in ("demo", "live", "manual"):
            return self.find(day, cmd)
        if cmd == "prepare":
            if not self.search or self.search[:2] != (body["key"], day) or time.monotonic()-self.search[4] > 600:
                raise Pause("候选列表已过期，请重新查询。")
            _, _, rooms, demo, _ = self.search
            room = next((r for r in rooms if r.room_id == body["room"]), None)
            if not room:
                raise Pause("请选择本次查询中的教室。")
            d = self.get("profile", DEFAULT)
            if not demo:
                validate(d)
                if self.record(day):
                    raise Pause("已有申请或未确认记录，请先核对本人借用记录。")
            activity = ActivityInfo(d["title"], "示例组织者" if demo else d["organizer"],
                                    "00000000000" if demo else d["phone"], "活动", d["details"], True)
            draft = build_application_draft(room, self.rules, activity, day)
            if validate_application_draft(draft, self.rules, rooms) or int(d["count"]) > room.seats:
                raise Pause("请核对活动字段、人数和教室容量。")
            if demo:
                return dict(msg=f"演练通过 · {day} · {room.room_id} · 已生成草稿，未提交",
                            preview=draft.to_dict())
            self.pending = None
            self.portal.prepare(room.room_id, room.seats, d)
            return self.offer("advance", day, room.room_id, "借用信息已填，请核对学校窗口。下一步可能创建真实记录")
        if cmd in ("advance", "resume", "submit"):
            if not self.pending or self.pending[:3] != (cmd, day, body.get("token")) or time.monotonic()-self.pending[4] > 900:
                raise Pause("确认已失效，请查看学校窗口与借用记录。")
            _, _, _, room, _ = self.pending
            self.pending = None
            data = self.get("profile")
            if cmd == "submit":
                self.status(day, "待核实提交结果")
                self.portal.submit(str(day), room)
                self.status(day, "已提交，待审核")
                return dict(msg="收到提交回执，请稍后查询终审状态")
            if cmd == "advance":
                with self.db:
                    created = self.db.execute("INSERT OR IGNORE INTO requests VALUES(?,?,?,?)",
                                              (str(day), room, data["title"], "待核对活动表单"))
                if not created.rowcount:
                    raise Pause("已锁定同日申请，请核对记录。")
                self.offer("resume", day, room, "")
                self.portal.advance()
            self.offer("resume", day, room, "")
            self.portal.activity(data)
            return self.offer("submit", day, room, "活动信息已填，请在学校窗口逐项核对后确认提交")
        raise Pause("未知操作。")

    def offer(self, action, day, room, msg):
        token = secrets.token_hex(16)
        self.pending = (action, day, token, room, time.monotonic())
        return dict(action=action, token=token, msg=msg)

    def run(self, cmd, body):
        try:
            out = self.act(cmd, body)
        except Pause as e:
            out = dict(error=True, msg=str(e))
        except (ValueError, KeyError, TypeError, AttributeError):
            out = dict(error=True, msg="请检查日期、字段与窗口状态。")
        except Exception as e:
            out = dict(error=True, msg=f"{self.portal.stage}未完成（{type(e).__name__}）。请核对学校窗口，勿重复提交。")
        if out.get("error") and self.pending and self.pending[0] == "resume":
            out.update(action="resume", token=self.pending[2])
        if "msg" in out:
            self.log(out["msg"])
        return out

    def tick(self, instant):
        plan = self.get("plan", "off")
        if plan == "off" or instant.weekday() != 0 or instant.hour not in (8, 15):
            return
        day = get_booking_date(instant.date())
        key = f"{instant.date()}-{instant.hour}-{plan}"
        with self.db:
            if not self.db.execute("INSERT OR IGNORE INTO jobs VALUES(?)", (key,)).rowcount:
                return
        if instant.hour == 15:
            if plan == "live" and self.record(day):
                self.run("history", {"day": str(day)})
            else:
                self.log("15:00 · 本周无待查的真实申请")
            return
        if self.pending or self.record(day):
            self.log("有待处理的申请，跳过自动查询")
            return
        if plan == "live" and self.run("login", {}).get("error"):
            return
        result = self.run(plan, {"day": str(day)})
        if result.get("chosen") and plan == "demo":
            self.run("prepare", dict(day=str(day), key=result["key"], room=result["chosen"]))
