"""Browser adapter. Keep all Playwright objects on the server's single worker."""
import os
import re
from urllib.parse import urlsplit

JX = "https://jxzygl.zju.edu.cn"
ONE = "https://one.zju.edu.cn"
VPN = "https://webvpn.zju.edu.cn"
LOAN = JX + "/zypt/teacher/roomLoan"
SERVICE = JX + "/zypt/loading?redirect=/teacher/roomLoan"
ROLES = (("leader", "HDFZR", "活动负责人"), ("organizer", "HDZZZ", "活动组织者"),
         ("teacher", "ZDLS", "指导老师"))


class Pause(Exception):
    """Only safe, actionable messages may reach the log."""


def trusted(page, origin):
    u = urlsplit(page.url)
    if u.scheme != "https":
        return False
    if u.netloc == origin[8:]:
        return True
    # WebVPN routes multiple sites on one host. Accept only explicitly selected paths.
    if u.netloc != VPN[8:]:
        return False
    path = {JX: r"/zypt/teacher/roomLoan/?", ONE: r"/infoplus/form/[0-9]+/render/?"}.get(origin)
    return bool(path and re.fullmatch(r"/https/[^/]+" + path, u.path))


def exact(text):
    return re.compile(r"^\s*" + r"\s*".join(map(re.escape, text)) + r"\s*$")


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
    match = re.compile(r"^\s*[*＊]?\s*(?:" + label + r")\s*[:：]?\s*$")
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
    elif select and "ant-select-selection-search-input" in (field.get_attribute("class") or ""):
        choose_ant(field, value)
    elif select:
        field.click()
        options = field.page.locator(
            '.el-select-dropdown__item:visible,[role=option]:visible,.ant-select-item-option:visible')
        unique(options.filter(has_text=re.compile(
            r"^\s*(?:第)?" + re.escape(value) + r"(?:教室|节)?\s*$")), "下拉选项").click()
    else:
        if field.get_attribute("placeholder") == "请输入，勿粘贴文本！":
            field.clear()
            field.press_sequentially(value, delay=35)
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


def choose_ant(field, value):
    page = field.page
    match = re.compile(r"^\s*" + re.escape(value) + r"(?:教室)?\s*$")
    selector = field.locator("xpath=ancestor::div[contains(@class,'ant-select-selector')][1]")
    if selector.locator(".ant-select-selection-item").filter(has_text=match).count():
        return
    selector.click()
    panel = page.locator(".ant-select-dropdown:visible").last
    panel.wait_for()
    panel.hover()
    for delta in [-1800] + [185]*14:
        options = panel.locator(".ant-select-item-option:visible").filter(has_text=match)
        if options.count():
            unique(options, value).click()
            selector.locator(".ant-select-selection-item").filter(has_text=match).first.wait_for()
            return
        page.mouse.wheel(0, delta)
        page.wait_for_timeout(160)
    raise Pause(f"下拉框内未找到「{value}」，请手动选择。")


def set_time(page, day):
    start = page.get_by_placeholder("开始日期", exact=True)
    end = page.get_by_placeholder("结束日期", exact=True)
    if [start.input_value(), end.input_value()] != [day, day]:
        start.click()
        for _ in range(2):
            calendar = page.locator(".ant-picker-dropdown:visible").last
            cell = calendar.locator(f'td.ant-picker-cell-in-view[title="{day}"]:visible')
            if not cell.count() or "disabled" in (cell.first.get_attribute("class") or ""):
                raise Pause("校历中未找到可选的目标日，请手动指定周六起止日期。")
            cell.first.click()
        start.press("Tab")
    for btn in page.locator(".jc-box button:visible").all():
        active = "ant-btn-primary" in btn.get_attribute("class").split()
        if active != (btn.inner_text().strip() in {"11", "12", "13"}):
            btn.click()


def verify_time(page, day):
    fields = [page.get_by_placeholder(x, exact=True).input_value() for x in ("开始日期", "结束日期")]
    selected = {x.strip() for x in page.locator(".jc-box button.ant-btn-primary:visible").all_inner_texts()}
    if fields != [day, day] or selected != {"11", "12", "13"}:
        raise Pause("学校窗口日期或节次不符，请重新查询。")


def card_rows(page):
    rows = {}
    for card in page.locator(".cards .card:visible").all():
        title = card.locator("p.title").inner_text()
        info = re.sub(r"\s", "", card.inner_text())
        name = re.search(r"紫金港北[3三]-[A-Za-z0-9-]+", title)
        seats = re.search(r"(?<!考试)座位数\s*[:：]\s*(\d+)", title)
        if not name or not seats:
            continue
        if "北三教学楼" not in info or "讲授型教室" not in info or not 30 <= int(seats[1]) <= 100:
            continue
        if name[0] in rows:
            raise Pause("同页存在重名教室，请在学校窗口核实。")
        rows[name[0]] = (int(seats[1]), card)
    return rows


def goto_page(page, number):
    pager = page.locator(".card-box .ant-pagination:visible")
    if not pager.count() and number == 1:
        return
    if pager.locator(".ant-pagination-item-active").inner_text().strip() == str(number):
        return
    cards = page.locator(".cards .card p.title:visible")
    previous = cards.all_inner_texts()
    link = pager.locator(f'li[title="{number}"]')
    if not link.count() and number > 1:
        link = pager.locator(".ant-pagination-next")
    unique(link, f"第 {number} 页").click()
    for _ in range(40):
        page.wait_for_timeout(150)
        if (pager.locator(".ant-pagination-item-active").inner_text().strip() == str(number)
                and cards.count() and cards.all_inner_texts() != previous
                and not page.locator(".ant-spin-spinning:visible").count()):
            return
    raise Pause("分页刷新未完成，请手动查房后读取当前页。")


def collect_cards(page, manual):
    if not manual:
        goto_page(page, 1)
    links = page.locator(".card-box .ant-pagination-item-active:visible")
    number = int(links.inner_text()) if links.count() else 1
    rooms, pages = {}, {}
    while True:
        for name, (size, _) in card_rows(page).items():
            if name in rooms:
                raise Pause("分页结果已变化，请重新查询。")
            rooms[name], pages[name] = size, number
        if manual or not page.locator(".card-box .ant-pagination-next:not(.ant-pagination-disabled):visible").count():
            break
        number += 1
        if number > 20:
            raise Pause("结果超过 20 页，请核对筛选条件。")
        goto_page(page, number)
    if not rooms:
        raise Pause("未识别教室卡片，请确认教学楼、类型、座位数与日期。")
    return rooms, pages


def check_review(rows, day, room, title):
    matches = [r for r in rows if r.get("开始日期") == day == r.get("结束日期")
               and r.get("借用事项全称") == title and r.get("教室名称") == room
               and re.search(r"第\s*11\s*[-~至]\s*13\s*节", r.get("借用时间", ""))]
    if len(matches) != 1:
        return "未找到唯一记录"
    row = matches[0]
    if row.get("撤销状态") == "已撤销":
        return "已撤销"
    if row.get("撤销状态") != "未撤销":
        return "状态待核对"
    if row.get("终审状态") == "审核通过":
        return "审核通过"
    if any(row.get(k) in ("审核不通过", "审核未通过", "已驳回") for k in ("初审状态", "终审状态")):
        return "审核未通过"
    if row.get("终审状态") in ("待审核", "审核中"):
        return "审核中"
    return "状态待核对"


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


def activity_radio(page, code, answer):
    return page.locator(
        f'input[type=radio][value="{answer}"]:is([name="radioList-field{code}"],[name="field{code}"])'
    )


def compact(text):
    """Normalize the two bracket styles and formatting whitespace used by InfoPlus."""
    return re.sub(r"[\s\u200b\ufeff]+", "", text).replace("（", "(").replace("）", ")")


def person_parts(text):
    name, sep, rest = compact(text).partition("(")
    if sep and rest.endswith(")"):
        return name, rest[:-1]
    return compact(text), ""


def person_matches(text, name, department):
    actual, unit = person_parts(text)
    return bool(actual) and actual == compact(name) and (not unit or unit == compact(department))


def option_index(texts, value, label, department=None):
    """Match complete labels, never prefixes or substrings of another name."""
    if department:
        people = [person_parts(text) for text in texts]
        same = [i for i, (name, _) in enumerate(people) if name == compact(value)]
        matches = [i for i in same if people[i][1] == compact(department)]
        if not matches and len(same) == 1 and not people[same[0]][1]:
            return same[0]
        if same and not matches:
            raise Pause(f"{label}姓名匹配，但所在单位不符或缺失，请核对活动资料。")
    else:
        matches = [i for i, text in enumerate(texts) if compact(text) == compact(value)]
    if not matches:
        raise Pause(f"{label}的候选中没有完整匹配项，请手动核对。")
    if len(matches) != 1:
        raise Pause(f"{label}有多个相同匹配项，请手选后继续。")
    return matches[0]


def choose_result(options, value, label, department=None, panel=None):
    """Wait through Select2's delayed search, loading rows and list replacement."""
    previous = None
    stable = 0
    for _ in range(50):
        options.page.wait_for_timeout(160)
        busy = panel is not None and panel.locator(
            ".loading-results:visible,[aria-busy=true]:visible"
        ).count()
        texts = [] if busy else options.all_inner_texts()
        stable = stable + 1 if texts and texts == previous else 0
        previous = texts
        if stable < 3:
            continue
        try:
            index = option_index(texts, value, label, department)
        except Pause:
            # A stale result can still be on screen while the network request starts.
            if stable < 8:
                continue
            raise
        if panel is not None and panel.locator(".select2-results__option--load-more:visible").count():
            raise Pause(f"{label}搜索结果还有下一页，请手选后继续。")
        if texts != options.all_inner_texts():
            stable = 0
            continue
        options.nth(index).click()
        return
    raise Pause(f"{label}未收到稳定的候选列表，请核对学校窗口的搜索结果。")


def select_info(field, value, label, department=None):
    """Use visible option labels, not the account ID stored in select.value."""
    page = field.page

    def selected():
        text = field.evaluate("e => (e.selectedOptions[0]?.textContent || '').trim()")
        return person_matches(text, value, department) if department else compact(text) == compact(value)

    if selected():
        return
    if "select2-hidden-accessible" not in (field.get_attribute("class") or ""):
        if department:
            raise Pause(f"请在学校窗口手动选择{label}，核对单位后继续。")
        put(field, value)
        return

    widget = field.locator("xpath=following-sibling::span[1]").get_by_role("combobox")
    panel = page.locator(".select2-dropdown:visible")
    operation = "打开下拉框"
    try:
        widget.click()
        panel.wait_for(timeout=5000)
        operation = "输入搜索词"
        search = panel.locator("input.select2-search__field:visible")
        if search.count():
            search.fill(value.strip())
            # Some InfoPlus widgets listen to keyup rather than input.
            search.dispatch_event("keyup", {"key": value.strip()[-1]})
        options = panel.locator(
            ".select2-results__option:visible:not(.loading-results):not(.select2-results__message)"
            ":not(.select2-results__option--load-more):not([aria-disabled=true]):not([role=group])"
        )
        operation = "读取或点击候选项"
        choose_result(options, value, label, department, panel)
        operation = "等待学校页面确认选择"
        panel.wait_for(state="hidden", timeout=5000)
        for _ in range(20):
            if selected():
                return
            page.wait_for_timeout(150)
        raise Pause(f"{label}已点击，但页面未回填对应选项，请核对后继续。")
    except Pause:
        raise
    except Exception as exc:
        raise Pause(f"{label}在「{operation}」时出错（{type(exc).__name__}），请核对后继续。") from exc
    finally:
        if panel.count():
            page.keyboard.press("Escape")


def submit_control(page):
    # InfoPlus duplicates the command in a hidden toolbar and a collapsed menu.
    return page.locator("a.command_button_content:visible,button:visible,[role=button]:visible").filter(
        has_text=exact("提交"))


class Portal:
    def __init__(self, directory, headless=False):
        self.directory, self.headless = directory, headless
        self.pw = self.ctx = self.page = None
        self.stage = "启动浏览器"
        self.loan_url = LOAN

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
        self.room_pages = {}
        self.day = day
        if not manual:
            page.get_by_text(exact("查询")).first.wait_for(timeout=8000)
            fill(page, "教学楼", "北三教学楼", select=True)
            fill(page, "教室类型", "讲授型", select=True)
            fill(page, "座位数", 30, 100)
            if page.locator(".jc-box button:visible").count():
                set_time(page, day)
                verify_time(page, day)
            else:
                fill(page, "起止时间|日期范围|借用日期", day, day)
                fill(page, "节次", 11, 13, select=True)
            with page.expect_response(lambda r: (trusted(r, JX) or trusted(r, VPN)) and r.request.resource_type in
                                      ("fetch", "xhr") and r.status == 200, timeout=10000) as response:
                button(page, "查询").click()
            response.value.finished()
            page.wait_for_timeout(500)
            page.locator(".el-loading-mask:visible").first.wait_for(state="hidden")
        self.stage = "读取可借教室"
        self.page = page
        if urlsplit(page.url).netloc == VPN[8:]:
            self.loan_url = VPN + urlsplit(page.url).path
        else:
            self.loan_url = LOAN
        if page.locator(".jc-box button:visible").count():
            verify_time(page, day)
            page.locator(".ant-spin-spinning:visible").first.wait_for(state="hidden")
            if page.locator(".cards .card:visible").count():
                rooms, self.room_pages = collect_cards(page, manual)
                return rooms
            if page.get_by_text(re.compile(r"^共\s*0\s*条$")).count():
                return {}
        rows = read_rows(page)
        if not rows and not page.get_by_text(re.compile("暂无数据|没有符合|无可用教室")).count():
            raise Pause("未识别可借表格，请检查筛选条件、表头与借用按钮。")
        return {rid: seats for rid, (seats, _) in rows.items()}

    def prepare(self, rid, seats, data):
        self.reopened = None
        self.stage = "填写借用信息"
        self.prepared_room = rid
        if not self.page or not trusted(self.page, JX):
            raise Pause("教室借用页已关闭或登录失效。")
        if self.room_pages:
            verify_time(self.page, self.day)
            goto_page(self.page, self.room_pages[rid])
            rows = card_rows(self.page)
        else:
            rows = read_rows(self.page)
        if rid not in rows or rows[rid][0] != seats:
            raise Pause("可借教室已变化，请重新查询。")
        if self.room_pages:
            page = self.page
            active = page.locator(".cards .card-active:visible")
            if page.locator(".card-box input[type=checkbox]:checked").count() or active.count():
                raise Pause("学校页面已有勾选，请先取消所有选择后再试。")
            rows[rid][1].locator("p.title").click()
            if active.count() != 1 or rid not in active.locator("p.title").inner_text():
                raise Pause("未能核对选中的教室，请在学校窗口检查。")
            page.get_by_role("button", name=exact("借用")).click()
        else:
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
        if any(trusted(p, ONE) and "/form/" in p.url for p in self.ctx.pages):
            raise Pause("已有活动表单窗口，请核对已有申请。")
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

    def reopen(self, address, day, room):
        if not re.fullmatch(r"https://one\.zju\.edu\.cn/infoplus/form/[0-9]+/render(?:\?theme=standard)?", address):
            raise Pause("请粘贴 one.zju.edu.cn 上的教室借用申请原始链接。")
        self.day, self.prepared_room, self.room_pages = day, room, {}
        self.reopened = urlsplit(address).path
        self.open(address)

    def activity(self, data):
        self.stage = "填写活动信息"
        page = self.form()
        reopened = getattr(self, "reopened", None)
        if reopened and urlsplit(page.url).path != reopened:
            raise Pause("当前表单与恢复链接不同，请核对申请。")
        self.stage = "等待可编辑的活动负责人字段"
        # Do not wait for a submit action before the form has even been filled.
        try:
            page.locator(
                'select[name="fieldHDFZR"]:enabled,input[name="fieldHDFZR"]:visible:enabled,'
                'input#fieldHDFZR:visible:enabled'
            ).first.wait_for(state="attached", timeout=30000)
        except Exception as exc:
            raise Pause("未找到可编辑的活动负责人字段，请核对登录、表单权限和加载状态，勿重新借用。") from exc
        if self.room_pages or reopened:
            visible = page.locator("body").inner_text() + " " + page.locator(
                "input:visible,textarea:visible").evaluate_all("els=>els.map(e=>e.value).join(' ')")
            if (self.day not in visible or self.prepared_room not in visible
                    or (reopened and not re.search(r"第\s*11\s*[-~至]\s*13\s*节", visible))):
                raise Pause("无法匹配活动页的日期或教室，请在学校窗口核对后手动填表。")
        for key, code, label in ROLES:
            self.stage = "选择" + label
            fields = controls(page, label, code)
            if len(fields) != 1:
                raise Pause("请在学校表单核对" + label + "。")
            if fields[0].evaluate("e=>e.tagName") == "SELECT":
                select_info(fields[0], data[key], label, data[key+"Dept"])
            elif not person_matches(fields[0].input_value(), data[key], data[key+"Dept"]):
                fields[0].fill(data[key])
                page.wait_for_timeout(700)
                choices = page.locator('.ui-menu-item:visible,[role=option]:visible,.select2-results__option:visible')
                choose_result(choices, data[key], label, data[key+"Dept"])
            self.stage = "填写" + label + "所在单位"
            units = controls(page, label+"所在单位", code+"SZXY")
            if len(units) == 1:
                unit = units[0]
                if unit.evaluate("e=>e.tagName") == "SELECT":
                    select_info(unit, data[key+"Dept"], label+"所在单位")
                elif unit.input_value().strip() != data[key+"Dept"]:
                    put(unit, data[key+"Dept"])
            self.stage = "填写" + label + "手机号码"
            fill(page, label+"手机号码", data[key+"Phone"], code=code+"SJHM")
        self.stage = "填写参与信息"
        for code, answer in (("SFQTXY", "是"), ("SFXWRY", "否"), ("SFGAT", "否"), ("SFYWJ", "否")):
            radio = activity_radio(page, code, "1" if answer == "是" else "2")
            if radio.count() == 1:
                radio.check()
            else:
                fill(page, "是否.*", answer, select=True, code=code)
        for code, label, value in (("QTXYRS", "参与人数", data["count"]),
                                   ("QTXYSJXY", "涉及学院", data["college"])):
            self.stage = "填写" + label
            field = page.locator(f'#field{code}:visible,[name="field{code}"]:visible')
            field.first.wait_for(timeout=5000)
            item = unique(field, label)
            if item.evaluate("e=>e.tagName") == "SELECT":
                select_info(item, value, label)
            else:
                put(item, value)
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
        unique(submit_control(page), "可见的提交按钮").click()
        page.get_by_text(re.compile("提交成功|申请成功|办理成功")).first.wait_for(timeout=10000)

    def verify_activity(self, data, room, day):
        """Scheduled submissions require all displayed values and exact time evidence."""
        page = self.form()
        visible = page.locator("body").inner_text() + " " + page.locator(
            "input:visible,textarea:visible,select:visible").evaluate_all(
            "els=>els.map(e=>e.selectedOptions?.[0]?.text || e.value).join(' ')")
        if not all(v in visible for v in [room, day, data["title"], data["phone"], data["details"]]):
            raise Pause("活动页的教室、日期或借用信息无法完整确认，已停止自动提交。")
        if not re.search(re.escape(day) + r"\s*~\s*" + re.escape(day) + r"\s*[(（]第11-13节[)）]", visible):
            raise Pause("无法精确核对活动时段，已停止自动提交。")
        for key, code, label in ROLES:
            for suffix, name in (("", ""), ("SZXY", "Dept"), ("SJHM", "Phone")):
                fields = controls(page, label + "自动核对", code+suffix)
                if len(fields) != 1:
                    raise Pause(f"{label}信息无法核实，已停止自动提交。")
                shown = fields[0].evaluate("e=>(e.selectedOptions?.[0]?.text || e.value).trim()")
                if not suffix:
                    valid = person_matches(shown, data[key], data[key+"Dept"])
                else:
                    valid = compact(shown) == compact(data[key+name])
                if not valid:
                    raise Pause(f"{label}信息无法核实，已停止自动提交。")
        for code, answer in (("SFQTXY", "1"), ("SFXWRY", "2"), ("SFGAT", "2"), ("SFYWJ", "2")):
            radio = activity_radio(page, code, answer)
            if radio.count() != 1 or not radio.is_checked():
                raise Pause("无法核实参加范围，已停止自动提交。")
        for code, key in (("QTXYRS", "count"), ("QTXYSJXY", "college")):
            if unique(page.locator(f'#field{code},[name="field{code}"]'), "参与情况").input_value() != data[key]:
                raise Pause("参与信息不一致，已停止自动提交。")

    def history(self, day, room, title):
        return check_review(self.records(), day, room, title)

    def check_conflicts(self, day):
        rows = self.records()
        totals = self.page.get_by_text(re.compile(r"^共\s*\d+\s*条$"))
        counts = [int(re.search(r"\d+", x.inner_text())[0]) for x in totals.all() if x.is_visible()]
        if counts != [len(rows)] or not rows:
            raise Pause("无法核实全部借用记录，请改为人工核对。")
        for row in rows:
            if not all(row.get(k) for k in ("开始日期", "结束日期", "撤销状态")):
                raise Pause("借用记录字段不完整，无法自动核对。")
            if row["开始日期"] <= day <= row["结束日期"] and row["撤销状态"] != "已撤销":
                raise Pause("学校已有当日借用记录，未重复申请。")

    def records(self):
        self.stage = "查询本人借用记录"
        self.open(self.loan_url)
        page = self.page
        page.get_by_text(exact("借用记录")).first.wait_for(timeout=12000)
        button(page, "借用记录").click()
        page.locator("tbody tr:visible").first.wait_for(timeout=8000)
        page.locator(".ant-spin-spinning:visible").first.wait_for(state="hidden")
        header = page.locator("thead:visible").filter(has_text="终审状态")
        if header.count() != 1:
            raise Pause("未识别终审状态列，请手动查看借用记录。")
        names = [x.strip() for x in header.locator("th").all_inner_texts()]
        # Ant Design may split the header and body into separate tables. Read only
        # the columns needed for matching, never copy phone numbers or people.
        columns = {"教室名称", "开始日期", "结束日期", "借用事项全称", "借用时间",
                   "初审状态", "终审状态", "撤销状态"}
        def current_rows():
            result = []
            for row in page.locator("tbody tr:visible").all():
                cells = row.locator("td")
                if cells.count() != len(names):
                    continue
                result.append({name: cells.nth(i).inner_text().strip()
                               for i, name in enumerate(names) if name in columns})
            return result

        rows = []
        current = current_rows()
        for _ in range(20):
            rows.extend(current)
            more = page.locator(".ant-pagination-next:not(.ant-pagination-disabled):visible")
            if not more.count():
                return rows
            unique(more, "借用记录下一页").click()
            for _ in range(30):
                page.wait_for_timeout(200)
                if page.locator(".ant-spin-spinning:visible").count():
                    continue
                updated = current_rows()
                if updated and updated != current:
                    current = updated
                    break
            else:
                raise Pause("借用记录刷新异常，请在官网核对。")
        raise Pause("借用记录超过读取上限，请在官网核对。")
