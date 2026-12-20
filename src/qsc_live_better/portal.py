"""Browser adapter. Keep all Playwright objects on the server's single worker."""
import json
import os
import re
import time
from urllib.parse import urlsplit

JX = "https://jxzygl.zju.edu.cn"
ONE = "https://one.zju.edu.cn"
LOAN = JX + "/zypt/teacher/roomLoan"
SERVICE = JX + "/zypt/loading?redirect=/teacher/roomLoan"
ROLES = (("leader", "HDFZR", "活动负责人"), ("organizer", "HDZZZ", "活动组织者"),
         ("teacher", "ZDLS", "指导老师"))


class Pause(Exception):
    """Only safe, actionable messages may reach the log."""


def trusted(page, origin):
    u = urlsplit(page.url)
    return u.scheme == "https" and u.netloc == origin[8:]


def exact(text):
    return re.compile(r"^\s*" + re.escape(text) + r"\s*$")


def unique(loc, hint):
    items = [v for v in loc.all() if v.is_visible()]
    if len(items) != 1:
        raise Pause(f"无法唯一定位「{hint}」，请在学校窗口核对。")
    return items[0]


def button(page, text):
    return unique(page.get_by_text(exact(text)), text)


def controls(page, label, code=""):
    selector = 'input:not([type=hidden]),textarea,select'
    if code:
        named = page.locator(f'#field{code},[name="field{code}"],#field{code}_Name')
        items = [x for x in named.all() if x.is_visible()]
        if items:
            return items
    match = re.compile(r"^\s*[*＊]?\s*" + label + r"\s*[:：]?\s*$")
    group = page.locator('.el-form-item,.ant-form-item,.form-group,tr').filter(
        has=page.locator('label,th,td,.el-form-item__label').filter(has_text=match))
    fields = group.locator(selector)
    items = [x for x in fields.all() if x.is_visible()]
    return items or [x for x in page.get_by_label(match).all() if x.is_visible()]


def put(field, value, select=False):
    value = str(value)
    if field.evaluate("e=>e.tagName") == "SELECT":
        options = field.locator("option").all_inner_texts()
        choices = [x.strip() for x in options if x.strip() in
                   (value, value+"教室", "第"+value+"节")]
        if len(choices) != 1:
            raise Pause("未找到唯一匹配的下拉选项。")
        field.select_option(label=choices[0])
    elif select:
        field.click()
        options = field.page.locator(
            '.el-select-dropdown__item:visible,[role=option]:visible,.ant-select-item-option:visible')
        unique(options.filter(has_text=re.compile(
            r"^\s*(?:第)?" + re.escape(value) + r"(?:教室|节)?\s*$")), "下拉选项").click()
    else:
        field.fill(value)
        field.press("Tab")
        if field.input_value().strip() != value:
            raise Pause("页面未保留已填内容，请手动核对。")


def fill(page, label, *values, select=False, code=""):
    fields = controls(page, label, code)
    if len(fields) != len(values):
        raise Pause("请在学校窗口设置「" + label + "」。")
    for field, value in zip(fields, values):
        put(field, value, select)


def read_rows(page):
    """Only consider displayed, enabled rows with unambiguous seat and room columns."""
    result = {}
    for table in page.locator("table:visible").all():
        headings = table.locator("thead th").all_inner_texts()
        if not headings:
            headings = page.locator(".el-table__header th").all_inner_texts()
        heads = [re.sub(r"\s", "", x) for x in headings]
        def column(names):
            return next((i for i, h in enumerate(heads) if h in names), None)
        name = column(("教室名称", "教室", "场地名称", "教室名", "教室编号"))
        size = column(("座位数", "教室容量", "容量", "座位", "座位数(人)", "容纳人数"))
        if None in (name, size):
            continue
        for row in table.locator("tbody tr:visible").all():
            cells = [x.strip() for x in row.locator("td").all_inner_texts()]
            if len(cells) <= max(name, size):
                continue
            rid, seats = cells[name], cells[size].rstrip("人座").strip()
            if not rid or not seats.isdecimal() or not 30 <= int(seats) <= 100:
                continue
            if not re.search("北[三3]", " ".join(cells)):
                continue
            kind = column(("教室类型", "场地类型", "类型"))
            if kind is not None and (kind >= len(cells) or "讲授" not in cells[kind]):
                continue
            actions = row.get_by_text(exact("借用"))
            if actions.count() != 1 or not actions.first.is_visible() or not actions.first.is_enabled():
                continue
            if rid in result:
                raise Pause("出现重名教室，请在学校窗口手动核实。")
            result[rid] = (int(seats), row)
    return result


def history_status(rows, day, room, title):
    matches = [r for r in rows if day in r and title in r and
               re.search(re.escape(room) + r"(?!\d)", r)]
    if len(matches) != 1:
        return "未找到唯一记录"
    cells = [s.strip() for s in matches[0].split("\t")]
    if "审核不通过" in cells or "已驳回" in cells or "审核未通过" in cells:
        return "审核未通过"
    if any("审核中" in s or "待审核" in s for s in cells):
        return "审核中"
    if "审核通过" in cells:
        return "审核通过"
    return "状态待核对"


class Portal:
    def __init__(self, directory, headless=False):
        self.directory, self.headless = directory, headless
        self.pw = self.ctx = self.page = None
        self.stage = "启动浏览器"

    def close(self):
        if self.ctx:
            self.ctx.close()
        if self.pw:
            self.pw.stop()
        self.ctx = self.pw = self.page = None

    def open(self, address=LOAN):
        self.stage = "打开教室借用页"
        if not self.ctx:
            from playwright.sync_api import sync_playwright
            self.pw = self.pw or sync_playwright().start()
            self.ctx = self.pw.chromium.launch_persistent_context(
                str(self.directory / "profile"), headless=self.headless,
                executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"),
                locale="zh-CN", timezone_id="Asia/Shanghai")
            self.ctx.on("close", self.disconnected)
            self.ctx.set_default_timeout(3500)
        self.page = next((p for p in self.ctx.pages if p.url == "about:blank"), None) or self.ctx.new_page()
        res = self.page.goto(address, wait_until="domcontentloaded", timeout=30000)
        if res and res.status >= 400:
            raise Pause(f"学校返回 HTTP {res.status}，请检查校园网与访问权限。")
        self.page.bring_to_front()

    def disconnected(self, *_):
        self.ctx = self.page = None

    def current(self, origin):
        if not self.ctx:
            raise Pause("请先打开学校窗口并完成登录。")
        pages = [p for p in self.ctx.pages if trusted(p, origin)]
        if not pages:
            raise Pause("请在学校窗口完成登录或二次认证，再继续。")
        return pages[-1]

    def search(self, day, manual=False):
        self.stage = "查询教室"
        page = self.current(JX)
        if not manual:
            page.get_by_text(exact("查询")).first.wait_for(timeout=8000)
            fill(page, "教学楼", "北三教学楼", select=True)
            fill(page, "教室类型", "讲授型", select=True)
            fill(page, "座位数", 30, 100)
            fill(page, "起止时间|日期范围|借用日期", day, day)
            fill(page, "节次", 11, 13, select=True)
            with page.expect_response(lambda r: trusted(r, JX) and r.request.resource_type in
                                      ("fetch", "xhr") and r.status == 200, timeout=10000) as response:
                button(page, "查询").click()
            response.value.finished()
            page.wait_for_timeout(500)
            page.locator(".el-loading-mask:visible").first.wait_for(state="hidden")
        self.stage = "读取可借教室"
        self.page = page
        rows = read_rows(page)
        if not rows and not page.get_by_text(re.compile("暂无数据|没有符合|无可用教室")).count():
            raise Pause("未识别可借表格，请检查筛选条件、表头与借用按钮。")
        return {rid: seats for rid, (seats, _) in rows.items()}

    def prepare(self, rid, seats, data):
        self.stage = "填写借用信息"
        if not self.page or not trusted(self.page, JX):
            raise Pause("教室借用页已关闭或登录失效。")
        rows = read_rows(self.page)
        if rid not in rows or rows[rid][0] != seats:
            raise Pause("可借教室已变化，请重新查询。")
        button(rows[rid][1], "借用").click()
        self.page.get_by_text(exact("下一步")).first.wait_for()
        fill(self.page, "联系电话", data["phone"])
        fill(self.page, "借用原因", "活动", select=True)
        fill(self.page, "详细理由(?:[（(].*?[）)])?", data["details"])
        fill(self.page, "借用事项全称", data["title"])

    def advance(self):
        self.stage = "打开活动申请"
        if not self.page or not trusted(self.page, JX):
            raise Pause("请返回学校借用页核对。")
        old = set(self.ctx.pages)
        button(self.page, "下一步").click()
        for _ in range(60):
            self.ctx.pages[0].wait_for_timeout(250)
            for p in self.ctx.pages:
                if (p not in old or p == self.page) and trusted(p, ONE) and "/form/" in p.url:
                    self.page = p
                    return
        raise Pause("请核查本人借用记录，并在新窗口完成登录或确认，再点「继续填表」。")

    def form(self):
        pages = [p for p in self.ctx.pages if trusted(p, ONE) and "/form/" in p.url] if self.ctx else []
        if len(pages) != 1:
            raise Pause("请只保留本次申请对应的一个 one.zju.edu.cn 表单窗口。")
        return pages[0]

    def activity(self, data):
        self.stage = "填写活动信息"
        page = self.form()
        page.get_by_text(exact("提交")).first.wait_for(timeout=12000)
        for key, code, label in ROLES:
            self.stage = "选择" + label
            fields = controls(page, label, code)
            if len(fields) != 1:
                raise Pause("请在学校表单核对" + label + "。")
            if fields[0].input_value().strip() != data[key]:
                fields[0].fill(data[key])
                page.wait_for_timeout(700)
                choices = page.locator('.ui-menu-item:visible,[role=option]:visible,.select2-results__option:visible')
                match = choices.filter(has_text=data[key]).filter(has_text=data[key+"Dept"])
                unique(match, label + "及所在单位").click()
            fill(page, label+"手机号码", data[key+"Phone"], code=code+"SJHM")
        self.stage = "填写参与信息"
        for code, answer in (("SFQTXY", "是"), ("SFXWRY", "否"), ("SFGAT", "否"), ("SFYWJ", "否")):
            radio = page.locator(f'input[name="field{code}"][type=radio][value="{1 if answer=="是" else 2}"]')
            if radio.count() == 1:
                radio.check()
            else:
                fill(page, "是否.*", answer, select=True, code=code)
        fill(page, "参与人数", data["count"], code="QTXYRS")
        fill(page, "涉及学院", data["college"], code="QTXYSJXY")
        self.page = page

    def submit(self, day, room):
        self.stage = "提交并核对回执"
        page = self.form()
        if self.page != page:
            raise Pause("活动窗口已更换，请手动核对。")
        visible = page.locator("body").inner_text() + " " + page.locator(
            "input:visible,textarea:visible").evaluate_all("els=>els.map(e=>e.value).join(' ')")
        if day not in visible or room not in visible:
            raise Pause("未能核对日期与教室，请在学校窗口手动核实。")
        button(page, "提交").click()
        page.get_by_text(re.compile("提交成功|申请成功|办理成功")).first.wait_for(timeout=10000)

    def history(self, day, room, title):
        self.stage = "查询本人借用记录"
        self.open()
        page = self.page
        page.get_by_text(exact("本人借用记录")).first.wait_for(timeout=12000)
        button(page, "本人借用记录").click()
        page.locator("tbody tr:visible").first.wait_for(timeout=8000)
        def rows():
            for row in page.locator("tbody tr:visible").all():
                yield "\t".join(row.locator("td").all_inner_texts())
        return history_status(rows(), day, room, title)
