"""Single-user desk. Server serializes commands. SQLite reservations survive restarts."""
import json
import re
import secrets
import sqlite3
import time
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

from .application import build_application_draft, validate_application_draft
from .config import load_booking_rules
from .models import ActivityInfo, Room
from .portal import LOAN, Pause, Portal, ROLES, valid_loan
from .room_filter import choose_room, filter_rooms
from .schedule import BUSINESS_TIMEZONE, get_booking_date

ROOT = Path(__file__).resolve().parents[2]
BUILDINGS = ("北一教学楼", "北二教学楼", "北三教学楼", "北四教学楼",
             "东一A教学楼", "东一B教学楼", "东二教学楼", "东六教学楼",
             "西一教学楼", "西二教学楼", "西三教学楼", "蒙民伟楼", "研究生教育综合楼")


def filters(rules):
    return dict(building=rules.building, min_seats=rules.min_seats, max_seats=rules.max_seats)


def with_filters(defaults, data):
    if not isinstance(data, dict) or set(data) != set(filters(defaults)):
        raise Pause("请填写完整的教室条件。")
    if data["building"] not in (*BUILDINGS, defaults.building):
        raise Pause("请选择紫金港校区的教学楼。")
    low, high = data["min_seats"], data["max_seats"]
    if type(low) is not int or type(high) is not int or not 1 <= low <= high <= 9999:
        raise Pause("座位数需为 1–9999 的整数，最少座位不能超过最多座位。")
    return replace(defaults, **data)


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
        CREATE TABLE IF NOT EXISTS followups(day TEXT PRIMARY KEY, due REAL NOT NULL, checked INTEGER DEFAULT 0);
        """)
        self.portal = Portal(directory, headless)
        self.notify_user = None
        self.defaults = load_booking_rules(ROOT / "config/default.json")
        self.rules = with_filters(self.defaults, self.get("filters", filters(self.defaults)))
        self.portal.rules = self.rules
        address = self.get("route", LOAN)
        if valid_loan(address):
            self.portal.loan_url = address
        self.demo_search = self.search = None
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
                    filters=filters(self.rules), defaults=filters(self.defaults), roomType=self.rules.room_type,
                    buildings=list(dict.fromkeys((self.defaults.building, *BUILDINGS))),
                    profile=self.get("profile", DEFAULT), plan=self.get("plan", "off"),
                    events=[dict(r) for r in self.db.execute("SELECT * FROM events ORDER BY id DESC LIMIT 16")],
                    records=[dict(r) for r in self.db.execute("""
                        SELECT r.*, f.due FROM requests r LEFT JOIN followups f
                        ON r.day=f.day AND f.checked=0 ORDER BY r.day DESC LIMIT 12
                    """)])

    def find(self, day, mode):
        # Opening another tab runs a demo automatically. It must not invalidate
        # the live candidate list or a confirmation on the school form.
        demo = mode == "demo"
        rules = self.rules
        if demo:
            sizes = (rules.min_seats, (rules.min_seats + rules.max_seats) // 2, rules.max_seats)
            rows = {f"演练 · {rules.building} {301+i}": n for i, n in enumerate(sizes)}
        else:
            self.search = self.pending = None
            rows = self.portal.search(str(day), mode == "manual")
            if valid_loan(self.portal.loan_url):
                self.save("route", self.portal.loan_url)
        candidates = filter_rooms(
            (Room(k, rules.building, rules.room_type, n, {day: rules.required_periods})
             for k, n in rows.items()), rules, day)
        count = int(self.get("profile", DEFAULT)["count"])
        eligible = [room for room in candidates if room.seats >= count]
        omitted = len(candidates) - len(eligible)
        candidates = eligible
        selected = choose_room(candidates)
        key = secrets.token_hex(16)
        result = (key, day, candidates, demo, time.monotonic())
        if demo:
            self.demo_search = result
        else:
            self.search = result
        return dict(key=key, rooms=[dict(name=r.room_id, seats=r.seats) for r in candidates],
                    chosen=selected.room_id if selected else "", mode=mode,
                    msg=f"{'演练' if demo else '学校页面'} · {day} 找到 {len(candidates)} 间候选教室"
                    + (f"，另有 {omitted} 间不足 {count} 座，已排除" if omitted else ""))

    def record(self, day):
        return self.db.execute("SELECT * FROM requests WHERE day=?", (str(day),)).fetchone()

    def status(self, day, state):
        with self.db:
            self.db.execute("UPDATE requests SET state=? WHERE day=?", (state, str(day)))

    def act(self, cmd, body):
        if cmd == "state":
            return self.state()
        if cmd == "filters":
            rules = with_filters(self.defaults, body["filters"])
            if rules == self.rules:
                return dict(msg="教室条件未变化")
            auto = self.get("plan") == "auto"
            if auto:
                self.save("plan", "off")
            self.save("filters", filters(rules))
            self.portal.rules = self.rules = rules
            self.demo_search = self.pending = self.search = None
            return dict(msg=f"已保存 {rules.building} · {rules.min_seats}–{rules.max_seats} 座"
                        + ("，自动提交已关闭，请重新授权" if auto else ""))
        if "filters" in body and body["filters"] != filters(self.rules):
            raise Pause("教室条件已变更，请刷新工作台后再操作。")
        if cmd == "save":
            validate(body["data"])
            auto_disabled = self.get("plan") == "auto"
            if auto_disabled:
                self.save("plan", "off")
                self.log("活动资料更改，自动提交已关闭")
            self.save("profile", body["data"])
            self.demo_search = self.search = self.pending = None
            return dict(msg="活动资料已保存在本机" + ("，自动提交已关闭" if auto_disabled else ""))
        if cmd in ("clear", "forget"):
            self.save("plan", "off")
            self.save("route", LOAN)
            self.portal.loan_url = LOAN
            if cmd == "clear":
                self.save("profile", DEFAULT)
            self.demo_search = self.search = self.pending = None
            self.portal.forget()
            if cmd == "forget":
                return dict(msg="已清除学校与 WebVPN 会话并停止计划，保留活动资料与申请记录")
            return dict(msg="已删除本机登录会话与人员资料，保留防重复记录")
        if cmd == "plan":
            mode = body["plan"]
            if mode == "auto":
                validate(self.get("profile", DEFAULT))
                if body.get("authorize") != "确认每周自动提交":
                    raise Pause("未确认每周自动提交，计划未更改。")
            if mode not in ("off", "demo", "live", "auto"):
                raise Pause("未知计划。")
            self.save("plan", mode)
            return dict(msg={"off": "定时任务已关闭", "demo": "已启用每周演练",
                             "auto": "已授权每周自动提交，请确保学校会话有效",
                             "live": "已启用周一查房与审核检查，提交需手动确认"}[mode])
        if cmd in ("vpn", "login"):
            self.portal.entry(vpn=cmd == "vpn")
            return dict(msg="已打开学校窗口。若出现认证提示，请登录后进入教室借用页。")
        day = date.fromisoformat(body["day"])
        if day.isoweekday() != 6:
            raise Pause("请选择周六。")
        if cmd == "history":
            record = self.record(day)
            if not record:
                raise Pause("本机无当日申请。")
            # A failed or ambiguous refresh must not keep displaying a current
            # approval. Leave unfinished forms and uncertain submissions locked.
            if record["state"] == "审核通过":
                self.status(day, "终审状态待核对")
            status = self.portal.history(str(day), record["room"], record["title"])
            if status in ("审核通过", "审核未通过", "审核中", "已撤销"):
                self.status(day, status)
                if self.pending and self.pending[1] == day:
                    self.pending = None
            result = {
                "审核通过": "终审状态为审核通过，预约成功",
                "审核中": "终审待定，请稍后查询",
                "审核未通过": "终审未通过",
                "已撤销": "已撤销",
            }.get(status, f"{status}，请核对学校记录")
            return dict(msg=f"{day} · {result}")
        if cmd == "release":
            if body.get("confirm") != str(day) or not self.record(day):
                raise Pause("请核对日期。")
            with self.db:
                self.db.execute("DELETE FROM requests WHERE day=?", (str(day),))
                self.db.execute("DELETE FROM followups WHERE day=?", (str(day),))
            self.search = self.pending = None
            return dict(msg="本机防重锁已解除，未更改学校记录")
        if day < now().date():
            raise Pause("日期已过，请重新选择。")
        if cmd == "reopen":
            record = self.record(day)
            if not record or record["state"] != "待核对活动表单":
                raise Pause("仅能恢复本机尚待填写的活动表单。")
            data = self.get("profile", DEFAULT)
            validate(data)
            if data["title"] != record["title"]:
                raise Pause("活动名称与原记录不符。")
            self.pending = self.search = None
            self.portal.reopen(body["address"].strip(), str(day), record["room"])
            return self.offer("resume", day, record["room"], "请在学校窗口核对原申请和登录状态，再点「继续填表」")
        if cmd in ("demo", "live", "manual"):
            return self.find(day, cmd)
        if cmd == "prepare":
            search = self.demo_search if self.demo_search and self.demo_search[0] == body["key"] else self.search
            if not search or search[:2] != (body["key"], day) or time.monotonic()-search[4] > 600:
                raise Pause("候选列表已过期，请重新查询。")
            _, _, rooms, demo, _ = search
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
            if cmd in ("resume", "submit"):
                # An old tab may still hold an offer after a review or a state
                # change. Claim the exact draft durably before clicking submit.
                match = " WHERE day=? AND room=? AND title=? AND state=?"
                values = (str(day), room, data["title"], "待核对活动表单")
                if cmd == "resume":
                    if not self.db.execute("SELECT 1 FROM requests" + match, values).fetchone():
                        raise Pause("申请记录已变化，请核对学校借用记录。")
                else:
                    with self.db:
                        claimed = self.db.execute("UPDATE requests SET state=?" + match,
                                                  ("待核实提交结果", *values)).rowcount
                    if not claimed:
                        raise Pause("申请记录已变化，已停止提交，请核对学校借用记录。")
            if cmd == "submit":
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
        previous = self.pending
        try:
            out = self.act(cmd, body)
        except Pause as e:
            out = dict(error=True, msg=str(e))
        except (ValueError, KeyError, TypeError, AttributeError):
            out = dict(error=True, msg="请检查日期、字段与窗口状态。")
        except Exception as e:
            out = dict(error=True, msg=f"{self.portal.stage}未完成（{type(e).__name__}）。请核对学校窗口，勿重复提交。")
        if (out.get("error") and cmd in ("advance", "resume") and self.pending
                and self.pending[0] == "resume" and str(self.pending[1]) == body.get("day")
                and self.pending != previous):
            out.update(action="resume", token=self.pending[2])
        if "msg" in out:
            self.log(out["msg"])
        return out

    def tick(self, instant):
        before = self.db.execute("SELECT max(id) FROM events").fetchone()[0]
        self._tick(instant)
        last = self.db.execute("SELECT id,msg FROM events ORDER BY id DESC LIMIT 1").fetchone()
        if last and last["id"] != before:
            print("定时任务 ·", last["msg"], flush=True)
            self.notify(last["msg"])

    def notify(self, message):
        import sys
        import subprocess
        if (self.notify_user or sys.platform == "darwin") and not self.portal.headless:
            # Only fixed text reaches the lock screen and AppleScript.
            notice = "定时任务有新结果，请查看运行记录"
            if message.endswith("终审状态为审核通过，预约成功"):
                notice = "终审通过，预约成功"
            elif message.endswith("终审待定，请稍后查询"):
                notice = "终审仍在审核，请稍后查询"
            elif message.endswith("终审未通过"):
                notice = "终审未通过，请查看学校记录"
            try:
                if self.notify_user:
                    self.notify_user(notice)
                    return
                subprocess.run(["/usr/bin/osascript", "-e",
                    f'display notification "{notice}" with title "求是潮 · 教室预约"'],
                    capture_output=True, timeout=4)
            except (OSError, subprocess.TimeoutExpired):
                pass

    def _claim(self, instant, slot, plan):
        # Use the original slot, not the actual wake hour. Old job keys remain valid.
        key = f"{instant.date()}-{slot}-{plan}"
        with self.db:
            return self.db.execute("INSERT OR IGNORE INTO jobs VALUES(?)", (key,)).rowcount == 1

    def _tick(self, instant):
        plan = self.get("plan", "off")
        if plan == "off":
            return
        instant = instant.astimezone(BUSINESS_TIMEZONE)
        if instant.weekday() == 0 and instant.hour >= 8:
            day = str(get_booking_date(instant.date()))
            if self._claim(instant, 8, plan):
                late = (instant.hour, instant.minute) > (8, 0)
                if late:
                    self.log(f"补跑周一 08:00 计划 · 目标日期 {day}")
                self._morning(day, plan, instant if late else None)
            if instant.hour >= 15 and self._claim(instant, 15, plan):
                # A late submission gets its own check instead of the 15:00 check.
                if plan in ("live", "auto") and self.record(day):
                    if not self.db.execute("SELECT 1 FROM followups WHERE day=?", (day,)).fetchone():
                        self.run("history", {"day": day})
                elif plan == "demo":
                    self.log("15:00 · 本地演练结束")
        if plan in ("live", "auto"):
            self._check_due(instant)

    def _check_due(self, instant):
        # Independent of Monday so a late-night attempt can be checked on Tuesday.
        rows = self.db.execute(
            "SELECT day FROM followups WHERE checked=0 AND due<=? AND day>=?",
            (instant.timestamp(), str(instant.date()))).fetchall()
        for row in rows:
            day = row["day"]
            with self.db:
                claimed = self.db.execute(
                    "UPDATE followups SET checked=1 WHERE day=? AND checked=0", (day,)).rowcount
            if claimed:
                self.log(f"{day} · 补跑后 3 小时核对终审状态")
                self.run("history", {"day": day})

    def _morning(self, day, plan, catchup):
        if self.pending and time.monotonic()-self.pending[4] > 900:
            self.pending = None
        if self.pending or self.record(day):
            self.log("有待处理的申请，跳过自动查询")
            return
        if plan == "auto":
            try:
                self.scheduled_booking(day, catchup)
            except Pause as exc:
                self.log(str(exc))
            except Exception:
                self.log("自动预约中止，请核对登录状态与学校记录，勿重复提交")
            return
        result = self.run(plan, {"day": str(day)})
        if result.get("chosen") and plan == "demo":
            self.run("prepare", dict(day=str(day), key=result["key"], room=result["chosen"]))

    def scheduled_booking(self, day, catchup=None):
        # Called only by tick after an explicitly authorized plan and a durable job claim.
        data = self.get("profile", DEFAULT)
        validate(data)
        self.portal.check_conflicts(day)
        self.portal.open(self.portal.loan_url)
        found = self.run("live", {"day": day})
        if not found.get("chosen"):
            return
        room = found["chosen"]
        first = self.run("prepare", dict(day=day, key=found["key"], room=room))
        if first.get("action") != "advance":
            return
        second = self.run("advance", dict(day=day, token=first["token"]))
        if second.get("action") != "submit":
            return
        self.portal.verify_activity(data, room, day)
        if catchup:
            # Save a fallback before the external action, even if the process is interrupted.
            self._schedule_check(day, catchup)
        self.run("submit", dict(day=day, token=second["token"]))
        if catchup:
            due = self._schedule_check(day, catchup)
            self.log(f"{day} · 将于 {due:%m/%d %H:%M} 核对终审状态")

    def _schedule_check(self, day, started):
        due = max(now(), started) + timedelta(hours=3)
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO followups(day,due) VALUES(?,?)",
                            (day, due.timestamp()))
        return due
