"""Browser adapter. Keep all Playwright objects on the server's single worker."""
import os
import re
import time
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from weakref import WeakKeyDictionary

from .config import load_booking_rules
from .session import remember, restore

JX = "https://jxzygl.zju.edu.cn"
ONE = "https://one.zju.edu.cn"
VPN = "https://webvpn.zju.edu.cn"
LOAN = JX + "/zypt/teacher/roomLoan"
VPN_LOAN = re.compile(re.escape(VPN) + r"/https/[A-Za-z0-9_-]+/zypt/teacher/roomLoan/?")
SERVICE = JX + "/zypt/loading?redirect=/teacher/roomLoan"
ROLES = (("leader", "HDFZR", "活动负责人"), ("organizer", "HDZZZ", "活动组织者"),
         ("teacher", "ZDLS", "指导老师"))


class Pause(Exception):
    """Only safe, actionable messages may reach the log."""


def valid_loan(url):
    return isinstance(url, str) and (url == LOAN or bool(VPN_LOAN.fullmatch(url)))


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


class QueryTimeout(Pause):
    """Only the read-only room search may be retried."""


def query_button(page):
    return page.get_by_role("button", name=exact("查询"))


def choose_date_tab(page):
    """The default search and the date/period tab both have a 查询 button."""
    tabs = page.get_by_text(exact("按日期节次借用")).and_(page.locator(":visible"))
    # Older versions render the building filter directly, without a tab bar.
    deadline = time.monotonic() + 15
    while True:
        require_session(page)
        count = tabs.count()
        if count > 1:
            raise Pause("检测到多个「按日期节次借用」入口，请手选后查询并读取当前页。")
        if count == 1:
            tab = tabs.first
            active = tab.evaluate("""el => !!el.closest(
                '[aria-selected="true"],[aria-pressed="true"],.ant-tabs-tab-active,' +
                '.ant-radio-button-wrapper-checked,.el-tabs__item.is-active')""")
            if not active:
                tab.click(timeout=5000)
            return
        if controls(page, "教学楼") or page.locator(".jc-box button:visible").count():
            return
        if time.monotonic() >= deadline:
            raise Pause("未找到「按日期节次借用」。请在学校窗口切到该页，查询后读取当前页。")
        page.wait_for_timeout(180)


def wait_query(page, timeout=18):
    """Observe rendered room results, including cached responses without XHR."""
    busy = page.locator(".ant-spin-spinning:visible,.el-loading-mask:visible")
    results = page.locator(".cards .card p.title:visible,tbody tr:visible").filter(
        has_text=re.compile("座位数|借用"))
    empty = page.get_by_text(re.compile(r"^\s*(?:共\s*0\s*条|暂无数据|没有符合.*|无可用教室)\s*$"))
    previous = results.all_inner_texts()
    old_first = results.first.element_handle() if previous else None
    seen_busy = False
    pending, succeeded = set(), set()

    def started(request):
        if request.resource_type in ("xhr", "fetch") and (trusted(request, JX) or trusted(request, VPN)):
            pending.add(request)

    def finished(request):
        if request in pending:
            pending.remove(request)
            response = request.response()
            if response and response.ok:
                succeeded.add(request)

    def failed(request):
        pending.discard(request)

    listeners = (("request", started), ("requestfinished", finished), ("requestfailed", failed))
    for event, handler in listeners:
        page.on(event, handler)
    try:
        query_button(page).click(timeout=8000)
        deadline = time.monotonic() + timeout
        stable, last = 0, None
        while time.monotonic() < deadline:
            page.wait_for_timeout(160)
            require_session(page)
            if busy.count():
                seen_busy = True
                stable = 0
                continue
            current = results.all_inner_texts()
            is_empty = not current and any(e.is_visible() for e in empty.all())
            refreshed = current != previous or (old_first is not None and not old_first.evaluate("e=>e.isConnected"))
            # If the same rows were reused, require a completed query cycle as well.
            complete = bool(succeeded) and not pending
            if not (current or is_empty) or not (refreshed or complete or (seen_busy and not pending)):
                stable = 0
                continue
            stable = stable + 1 if current == last else 1
            last = current
            if stable >= (5 if is_empty or not refreshed else 3):
                return
        raise QueryTimeout("学校页面尚未显示本次查询结果")
    finally:
        for event, handler in listeners:
            page.remove_listener(event, handler)
        if old_first is not None:
            old_first.dispose()


def choose_ant(field, value):
    selector = field.locator("xpath=ancestor::div[contains(@class,'ant-select-selector')][1]")
    choose_selector(selector, value)


def choose_selector(selector, value):
    page = selector.page
    match = re.compile(r"^\s*" + re.escape(value) + r"(?:教室)?\s*$")
    if selector.locator(".ant-select-selection-item").filter(has_text=match).count():
        return
    if not selector.locator('[aria-expanded="true"]').count():
        selector.click(timeout=7000)
    panel = page.locator(".ant-select-dropdown:visible").last
    panel.wait_for(timeout=8000)
    panel.hover()
    panel.locator(".ant-select-item-option:visible").first.wait_for(timeout=8000)
    for delta in [-1800] + [185]*14:
        options = panel.locator(".ant-select-item-option:visible").filter(has_text=match)
        if options.count():
            unique(options, value).click()
            selector.locator(".ant-select-selection-item").filter(has_text=match).first.wait_for()
            return
        page.mouse.wheel(0, delta)
        page.wait_for_timeout(160)
    raise Pause(f"下拉框内未找到「{value}」，请手动选择。")


def query_choice(page, label, value, timeout=5):
    """Wait for one labelled filter. A visible Ant widget can have a hidden input."""
    match = re.compile(r"^\s*[*＊]?\s*" + r"\s*".join(label) + r"\s*[:：]?\s*$")
    labels = page.locator("label,.ant-form-item-label,.el-form-item__label").filter(has_text=match)
    titles = page.locator(f'label[title="{label}"]')
    groups = page.locator(".ant-form-item:visible,.el-form-item:visible,.form-group:visible").filter(
        has=labels.or_(titles))
    selectors = groups.locator(".ant-select-selector:visible")
    deadline = time.monotonic() + timeout
    while True:
        require_session(page)
        fields = controls(page, label)
        count = selectors.count()
        if len(fields) > 1 or count > 1 or groups.count() > 1:
            raise Pause(f"有多个「{label}」筛选框，请在学校窗口只保留一组查房条件。")
        if count == 1:
            # Never choose an arbitrary control from a second form.
            if fields and not selectors.locator("input:visible").and_(fields[0]).count():
                raise Pause(f"「{label}」控件不唯一，请手动设置后读取当前页。")
            return choose_selector(selectors, value)
        if len(fields) == 1:
            return put(fields[0], value, select=True)
        if time.monotonic() >= deadline:
            break
        page.wait_for_timeout(150)
    if page.locator("thead:visible").filter(has_text="终审状态").count():
        raise Pause("当前显示借用记录，请切回教室借用查询页，再重新查询。")
    raise Pause(f"未找到「{label}」筛选框。请确认已选「按日期节次借用」、选好角色和学期，"
                "并展开查房条件。也可在学校窗口查询后读取当前页。")


def set_time(page, day):
    start = page.get_by_placeholder("开始日期", exact=True)
    end = page.get_by_placeholder("结束日期", exact=True)
    if [start.input_value(), end.input_value()] != [day, day]:
        start.click()
        for _ in range(2):
            calendar = page.locator(".ant-picker-dropdown:visible").last
            cell = calendar.locator(f'td.ant-picker-cell-in-view[title="{day}"]:visible')
            cell.first.wait_for(timeout=5000)
            if "disabled" in (cell.first.get_attribute("class") or ""):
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


def card_rows(page, rules):
    rows = {}
    for card in page.locator(".cards .card:visible").all():
        title = card.locator("p.title").inner_text()
        info = re.sub(r"\s", "", card.inner_text())
        seats = re.search(r"(?<!考试)座位数\s*[:：]\s*(\d+)", title)
        if not seats or not rules.min_seats <= int(seats[1]) <= rules.max_seats:
            continue
        name = title[:seats.start()].strip()
        if not name or not re.search(r"教学楼[:：]" + re.escape(rules.building)
                                     + r"(?=考试座位数|教室类型|校区|$)", info):
            continue
        if rules.room_type + "教室" not in info or ("校区：" in info and "校区：紫金港校区" not in info):
            continue
        if name in rows:
            raise Pause("同页存在重名教室，请在学校窗口核实。")
        rows[name] = (int(seats[1]), card)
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
    for _ in range(75):
        page.wait_for_timeout(170)
        require_session(page)
        if (pager.locator(".ant-pagination-item-active").inner_text().strip() == str(number)
                and cards.count() and cards.all_inner_texts() != previous
                and not page.locator(".ant-spin-spinning:visible").count()):
            return
    raise QueryTimeout("分页刷新未完成")


def collect_cards(page, manual, rules):
    if not manual:
        goto_page(page, 1)
    links = page.locator(".card-box .ant-pagination-item-active:visible")
    number = int(links.inner_text()) if links.count() else 1
    rooms, pages = {}, {}
    while True:
        for name, (size, _) in card_rows(page, rules).items():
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


def room_in_text(room, text):
    """Allow surrounding Chinese labels, but never match 301 inside 3010 or 301A."""
    return re.search(r"(?<![0-9A-Za-z-])" + re.escape(room) + r"(?![0-9A-Za-z-])", text) is not None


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
    # Only the final decision on the unique active request determines approval.
    final = row.get("终审状态")
    if final == "审核通过":
        return "审核通过"
    if final in ("审核不通过", "审核未通过", "已驳回"):
        return "审核未通过"
    if final in ("待审核", "审核中"):
        return "审核中"
    return "状态待核对"


def read_rows(page, rules):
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
        building = column(("教学楼", "教学楼名称", "楼宇"))
        short = rules.building.removesuffix("教学楼")
        numeric = short.translate(str.maketrans("一二三四五六七八九", "123456789"))
        aliases = "|".join(map(re.escape, (rules.building, short, numeric)))
        for row in table.locator("tbody tr:visible").all():
            cells = [x.strip() for x in row.locator("td").all_inner_texts()]
            if len(cells) <= max(name, size):
                continue
            rid, seats = cells[name], cells[size].rstrip("人座").strip()
            if not rid or not seats.isdecimal() or not rules.min_seats <= int(seats) <= rules.max_seats:
                continue
            if building is not None:
                if building >= len(cells) or cells[building] != rules.building:
                    continue
            elif not re.match(r"^(?:紫金港(?:校区)?)?(?:" + aliases + r")(?=[\d -])", rid):
                continue
            kind = column(("教室类型", "场地类型", "类型"))
            if kind is not None and (kind >= len(cells) or cells[kind].removesuffix("教室") != rules.room_type):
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
        require_session(options.page)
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
        # InfoPlus appends "load more…" even to a single exact person result.
        # It is a navigation row, not evidence of a duplicate. Only allow the
        # bare-name fallback when we know that the result list is complete.
        if (department and not person_parts(texts[index])[1] and panel is not None
                and panel.locator(".select2-results__option--load-more:visible").count()):
            raise Pause(f"{label}候选没有显示单位，且还有其他结果，请手动核对。")
        if texts != options.all_inner_texts():
            stable = 0
            continue
        options.nth(index).click()
        return
    raise Pause(f"{label}未收到稳定的候选列表，请核对学校窗口的搜索结果。")


def session_expired(page):
    dialogs = page.locator(
        ".overlay.active:visible,.dialog_body:visible,[role=dialog]:visible,"
        ".ant-modal:visible,.ant-message:visible,.el-message-box:visible"
    )
    return bool(dialogs.filter(has_text=re.compile(
        r"login has timed out|session (?:has )?expired|relogin|"
        r"(?:登录|登陆|会话).{0,8}(?:超时|失效|过期)|重新(?:登录|登陆)", re.I
    )).count())


def require_session(page):
    if session_expired(page) or urlsplit(page.url).hostname == "zjuam.zju.edu.cn":
        raise Pause("工作台的独立 Chromium 登录已过期，请在该窗口重新登录后继续。未保存时不要刷新。")


def widget_open(field):
    return field.locator("xpath=following-sibling::span[1]").locator('[aria-expanded="true"]').count() > 0


def open_combo(field, panel, label):
    """Prefer the rendered control. Never toggle an already-open Select2 closed."""
    from playwright.sync_api import TimeoutError as PlaywrightTimeout

    page = field.page
    require_session(page)
    wrapper = field.locator("xpath=following-sibling::span[1]")
    widget = wrapper.locator(".select2-selection:visible,[role=combobox]:visible").first
    try:
        widget.wait_for(timeout=8000)
    except PlaywrightTimeout as exc:
        require_session(page)
        raise Pause(f"{label}选择框未显示，请确认工作台独立窗口内的表单可编辑。") from exc
    for attempt in range(2):
        require_session(page)
        if widget.get_attribute("aria-expanded") == "true" and panel.count():
            return
        target = widget.locator(".select2-selection__arrow:visible")
        try:
            if widget.get_attribute("aria-expanded") != "true":
                if panel.count():
                    raise Pause(f"请先关闭其他下拉菜单，再继续选择{label}。")
                if attempt and target.count():
                    target.first.click(timeout=4500)
                else:
                    widget.click(timeout=5000)
            panel.wait_for(timeout=4000)
            require_session(page)
            return
        except PlaywrightTimeout:
            require_session(page)
            if panel.count() and widget.get_attribute("aria-expanded") != "false":
                return
            if attempt:
                covered = widget.evaluate("""el => {
                    const r = el.getBoundingClientRect();
                    const center = document.elementFromPoint(r.left+r.width/2, r.top+r.height/2);
                    return center && !el.contains(center);
                }""")
                if covered:
                    raise Pause(f"{label}被遮挡，请先处理工作台独立窗口中的遮罩或弹窗。")
                raise Pause(f"{label}菜单未展开，请在工作台独立窗口手动展开后点「继续填表」。")
            page.wait_for_timeout(350)


def ready_option(options, value, label, department):
    # Some forms preload a short list. Do not clear it by typing a new query.
    texts = options.all_inner_texts()
    if not texts:
        return False
    try:
        option_index(texts, value, label, department)
        return True
    except Pause:
        return False


def select_info(field, value, label, department=None):
    """Use visible option labels, not the account ID stored in select.value."""
    page = field.page

    def selected():
        text = field.evaluate("e => (e.selectedOptions[0]?.textContent || '').trim()")
        return person_matches(text, value, department) if department else compact(text) == compact(value)

    require_session(page)
    if selected():
        return
    if "select2-hidden-accessible" not in (field.get_attribute("class") or ""):
        if department:
            raise Pause(f"请在学校窗口手动选择{label}，核对单位后继续。")
        put(field, value)
        return

    panel = page.locator(".select2-dropdown:visible")
    operation = "打开下拉框"
    try:
        open_combo(field, panel, label)
        operation = "读取现有候选"
        search = panel.locator("input.select2-search__field:visible")
        options = panel.locator(
            ".select2-results__option:visible:not(.loading-results):not(.select2-results__message)"
            ":not(.select2-results__option--load-more):not([aria-disabled=true]):not([role=group])"
        )
        for _ in range(5):
            require_session(page)
            if options.count():
                break
            page.wait_for_timeout(100)
        if not ready_option(options, value, label, department) and search.count():
            operation = "输入搜索词"
            search.fill(value.strip())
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
        require_session(page)
        raise Pause(f"{label}在「{operation}」时出错（{type(exc).__name__}），请核对后继续。") from exc
    finally:
        if panel.count() and widget_open(field) and not session_expired(page):
            page.keyboard.press("Escape")


def verify_people(page, data):
    for key, code, label in ROLES:
        for suffix, name in (("", ""), ("SZXY", "Dept"), ("SJHM", "Phone")):
            fields = controls(page, label + "自动核对", code+suffix)
            if len(fields) != 1:
                raise Pause(f"{label}信息无法核实，请检查姓名、单位和手机号。")
            shown = fields[0].evaluate("e=>(e.selectedOptions?.[0]?.text || e.value).trim()")
            if not suffix:
                valid = person_matches(shown, data[key], data[key+"Dept"])
            else:
                valid = compact(shown) == compact(data[key+name])
            if not valid:
                raise Pause(f"{label}信息无法核实，请检查姓名、单位和手机号。")


def submit_control(page):
    # InfoPlus duplicates the command in a hidden toolbar and a collapsed menu.
    return page.locator("a.command_button_content:visible,button:visible,[role=button]:visible").filter(
        has_text=exact("提交"))


def submission_receipt(page):
    return page.get_by_text(re.compile("提交成功|申请成功|办理成功")).and_(page.locator(":visible")).first


class Portal:
    def __init__(self, directory, headless=False):
        self.directory, self.headless = directory, headless
        self.pw = self.ctx = self.page = None
        self.receipts = WeakKeyDictionary()
        self.stage = "启动浏览器"
        self.loan_url = LOAN
        self.rules = load_booking_rules(Path(__file__).resolve().parents[2] / "config/default.json")

    def checkpoint(self):
        if self.ctx:
            try:
                remember(self.ctx, self.directory / "profile")
            except Exception:
                # A window may have closed between the timer and the read.
                # Never let session maintenance interrupt a booking or log tokens.
                if self.ctx:
                    print("本次登录会话未能保存，下次可能需要重新认证。", flush=True)

    def close(self, save=True):
        if self.ctx:
            if save:
                self.checkpoint()
        if self.ctx:
            self.ctx.close()
        if self.pw:
            self.pw.stop()
        self.ctx = self.pw = self.page = None

    def forget(self):
        import shutil
        self.close(save=False)
        profile = self.directory / "profile"
        if profile.exists():
            shutil.rmtree(profile)

    def entry(self, vpn=False):
        """Focus an existing loan tab without reloading an unfinished form."""
        pages = list(reversed(self.ctx.pages)) if self.ctx else []
        address = (self.loan_url if self.loan_url != LOAN else VPN + "/") if vpn else LOAN
        for page in pages:
            url = urlsplit(page.url)
            if url.scheme != "https" or url.netloc != (VPN if vpn else JX)[8:]:
                continue
            if trusted(page, JX) and url.path.rstrip("/").endswith("/zypt/teacher/roomLoan"):
                self.page = page
                page.bring_to_front()
                return
        for page in pages:
            if ((vpn and trusted(page, VPN) and not trusted(page, ONE) and not trusted(page, JX))
                    or (not vpn and page.url.startswith("https://zjuam.zju.edu.cn/"))):
                page.bring_to_front()
                return
        self.open(address)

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
            try:
                restore(self.ctx, self.directory / "profile")
            except Exception:
                print("无法恢复上次登录，请在学校窗口重新认证。", flush=True)
        self.page = next((p for p in self.ctx.pages if p.url == "about:blank"), None) or self.ctx.new_page()
        res = self.page.goto(address, wait_until="domcontentloaded", timeout=30000)
        if res and res.status >= 400:
            raise Pause(f"学校返回 HTTP {res.status}，请检查校园网与访问权限。")
        self.page.bring_to_front()

    def disconnected(self, *_):
        self.ctx = self.page = None
        self.receipts.clear()

    def current(self, origin):
        if not self.ctx:
            raise Pause("请先打开学校窗口并完成登录。")
        pages = [p for p in self.ctx.pages if trusted(p, origin)]
        if not pages:
            raise Pause("请在学校窗口完成登录或二次认证，再继续。")
        loans = [p for p in pages if urlsplit(p.url).path.rstrip("/").endswith("/zypt/teacher/roomLoan")]
        if loans:
            return self.page if self.page in loans else loans[-1]
        return pages[-1]

    def search(self, day, manual=False):
        from playwright.sync_api import TimeoutError as PlaywrightTimeout

        self.stage = "定位教室借用窗口"
        if not manual and not (self.ctx and any(trusted(p, JX) for p in self.ctx.pages)):
            self.entry(vpn=self.loan_url != LOAN)
        page = self.current(JX)
        page.bring_to_front()
        self.room_pages = {}
        self.day = day
        for attempt in range(2):
            require_session(page)
            try:
                if not manual:
                    self._query(page, day)
                return self._read_results(page, day, manual)
            except (PlaywrightTimeout, QueryTimeout) as exc:
                require_session(page)
                if manual or attempt or not trusted(page, JX):
                    suffix = "已自动重试一次。" if attempt else ""
                    raise Pause(f"「{self.stage}」超时。{suffix}请在学校窗口核对条件后读取当前页。") from exc
                # No borrowing, navigation or form submission is retried.
                if page.locator(".ant-select-dropdown:visible,.ant-picker-dropdown:visible").count():
                    page.keyboard.press("Escape")
                page.wait_for_timeout(900)

    def _query(self, page, day):
        self.stage = "切换按日期节次借用"
        choose_date_tab(page)
        self.stage = "等待查房页面就绪"
        query_button(page).first.wait_for(timeout=15000)
        page.locator(".ant-spin-spinning:visible,.el-loading-mask:visible").first.wait_for(
            state="hidden", timeout=12000)
        require_session(page)
        self.stage = "选择" + self.rules.building
        query_choice(page, "教学楼", self.rules.building)
        self.stage = "选择教室类型"
        query_choice(page, "教室类型", self.rules.room_type)
        self.stage = "填写座位数"
        fill(page, "座位数", self.rules.min_seats, self.rules.max_seats)
        self.stage = "选择日期和节次"
        if page.locator(".jc-box button:visible").count():
            set_time(page, day)
            verify_time(page, day)
        else:
            fill(page, "起止时间|日期范围|借用日期", day, day)
            fill(page, "节次", 11, 13, select=True)
        self.stage = "等待查房结果"
        wait_query(page)

    def _read_results(self, page, day, manual):
        self.stage = "读取可借教室"
        self.page = page
        route = VPN + urlsplit(page.url).path
        self.loan_url = route if trusted(page, VPN) and valid_loan(route) else LOAN
        self.checkpoint()
        if page.locator(".jc-box button:visible").count():
            verify_time(page, day)
            page.locator(".ant-spin-spinning:visible").first.wait_for(state="hidden")
            if page.locator(".cards .card:visible").count():
                rooms, self.room_pages = collect_cards(page, manual, self.rules)
                return rooms
            if page.get_by_text(re.compile(r"^共\s*0\s*条$")).count():
                return {}
        rows = read_rows(page, self.rules)
        if not rows and not page.get_by_text(re.compile("暂无数据|没有符合|无可用教室")).count():
            raise Pause("未识别可借表格，请检查筛选条件、表头与借用按钮。")
        return {rid: seats for rid, (seats, _) in rows.items()}

    def prepare(self, rid, seats, data):
        self.reopened = None
        self.stage = "填写借用信息"
        self.prepared_room = rid
        if not self.page or not trusted(self.page, JX):
            raise Pause("教室借用页已关闭或登录失效。")
        self.check_open_forms()
        if self.room_pages:
            verify_time(self.page, self.day)
            goto_page(self.page, self.room_pages[rid])
            rows = card_rows(self.page, self.rules)
        else:
            rows = read_rows(self.page, self.rules)
        if rid not in rows or rows[rid][0] != seats:
            raise Pause("可借教室已变化，请重新查询。")
        if self.room_pages:
            page = self.page
            active = page.locator(".cards .card-active:visible")
            if page.locator(".card-box input[type=checkbox]:checked").count() or active.count():
                raise Pause("学校页面已有勾选，请先取消所有选择后再试。")
            rows[rid][1].locator("p.title").click()
            if active.count() != 1 or not room_in_text(rid, active.locator("p.title").inner_text()):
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
        self.check_open_forms()
        old = set(self.ctx.pages)
        button(self.page, "下一步").click()
        for _ in range(60):
            self.ctx.pages[0].wait_for_timeout(250)
            for p in self.ctx.pages:
                if (p not in old or p == self.page) and trusted(p, ONE) and "/form/" in p.url:
                    self.page = p
                    return
        raise Pause("请核查本人借用记录，并在新窗口完成登录或确认，再点「继续填表」。")

    def active_forms(self):
        # A receipt can stay open across weeks. Only exclude the same page and
        # URL we observed after a click, while it still shows a read-only receipt.
        for page in self.ctx.pages if self.ctx else ():
            if not trusted(page, ONE) or "/form/" not in page.url:
                continue
            if (self.receipts.get(page) == page.url and submission_receipt(page).is_visible()
                    and not submit_control(page).count()):
                continue
            yield page

    def check_open_forms(self):
        if any(self.active_forms()):
            raise Pause("已有活动表单窗口，请核对已有申请。")

    def form(self):
        pages = list(self.active_forms())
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
        page.bring_to_front()
        reopened = getattr(self, "reopened", None)
        if reopened and urlsplit(page.url).path != reopened:
            raise Pause("当前表单与恢复链接不同，请核对申请。")
        require_session(page)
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
            if (self.day not in visible or not room_in_text(self.prepared_room, visible)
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
        # An asynchronous person change can reset the department or phone later.
        # Re-read the rendered person rows before offering a submission action.
        self.stage = "核对活动人员"
        require_session(page)
        if page.locator('select[name="fieldHDFZR"]').count():
            verify_people(page, data)
        self.page = page

    def submit(self, day, room):
        self.stage = "提交并核对回执"
        page = self.form()
        if self.page != page:
            raise Pause("活动窗口已更换，请手动核对。")
        visible = page.locator("body").inner_text() + " " + page.locator(
            "input:visible,textarea:visible").evaluate_all("els=>els.map(e=>e.value).join(' ')")
        if day not in visible or not room_in_text(room, visible):
            raise Pause("未能核对日期与教室，请在学校窗口手动核实。")
        receipt = submission_receipt(page)
        if receipt.is_visible():
            raise Pause("活动页已有提交回执，请查询学校借用记录，勿重复提交。")
        unique(submit_control(page), "可见的提交按钮").click()
        receipt.wait_for(timeout=10000)
        self.receipts[page] = page.url

    def verify_activity(self, data, room, day):
        """Scheduled submissions require all displayed values and exact time evidence."""
        page = self.form()
        visible = page.locator("body").inner_text() + " " + page.locator(
            "input:visible,textarea:visible,select:visible").evaluate_all(
            "els=>els.map(e=>e.selectedOptions?.[0]?.text || e.value).join(' ')")
        if not room_in_text(room, visible) or not all(
                v in visible for v in [day, data["title"], data["phone"], data["details"]]):
            raise Pause("活动页的教室、日期或借用信息无法完整确认，已停止自动提交。")
        if not re.search(re.escape(day) + r"\s*~\s*" + re.escape(day) + r"\s*[(（]第11-13节[)）]", visible):
            raise Pause("无法精确核对活动时段，已停止自动提交。")
        verify_people(page, data)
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
        target = date.fromisoformat(day)
        for row in rows:
            if not all(row.get(k) for k in ("开始日期", "结束日期", "撤销状态")):
                raise Pause("借用记录字段不完整，无法自动核对。")
            try:
                start = date.fromisoformat(row["开始日期"])
                end = date.fromisoformat(row["结束日期"])
            except (TypeError, ValueError) as exc:
                raise Pause("无法识别借用记录日期，请改为人工核对。") from exc
            if start > end:
                raise Pause("借用记录起止日期异常，请改为人工核对。")
            if start <= target <= end and row["撤销状态"] != "已撤销":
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
                   "终审状态", "撤销状态"}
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
