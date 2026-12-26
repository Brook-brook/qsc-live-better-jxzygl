"""Offline integration tests. All school traffic is intercepted, no credential input."""
import os
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import HTTPServer
from unittest.mock import Mock, patch

from playwright.sync_api import sync_playwright

from qsc_live_better.desk import DEFAULT, Desk
from qsc_live_better.portal import JX, ONE, LOAN, Pause, Portal, ROLES
from qsc_live_better.schedule import BUSINESS_TIMEZONE
from qsc_live_better.server import Handler
from qsc_live_better.session import snapshot, read_snapshot

DAY = "2026-12-26"
PROFILE = {k: v or ("13900000000" if "phone" in k.lower() else "示例人员") for k, v in DEFAULT.items()}


def group(name, html):
    return f'<div class="el-form-item"><label>{name}</label>{html}</div>'


def select(value):
    return f'<select><option>{value}</option></select>'


LOAN_HTML = "".join([
    group("教学楼", select("北三教学楼")), group("教室类型", select("讲授型教室")),
    group("座位数", "<input><input>"), group("起止时间", "<input><input>"),
    group("节次", select("第11节")+select("第13节")),
    """<button onclick="fetch('/rows').then(r=>r.text()).then(t=>document.querySelector('tbody').innerHTML=t)">查询</button>
    <table><thead><tr><th>教室</th><th>座位数</th></tr></thead><tbody></tbody></table>""",
    group("联系电话", "<input>"), group("借用原因", select("活动")),
    group("详细理由", "<textarea></textarea>"), group("借用事项全称", "<input>"),
    f"""<button onclick="location.href='{ONE}/infoplus/form/123/render'">下一步</button>
    <button onclick="document.querySelector('#review').hidden=false">借用记录</button>
    <table hidden id="review"><thead><tr><th>教室名称</th><th>开始日期</th><th>结束日期</th>
    <th>借用事项全称</th><th>借用时间</th><th>初审状态</th><th>终审状态</th><th>撤销状态</th></tr></thead>
    <tbody><tr><td>北三301</td><td>{DAY}</td><td>{DAY}</td><td>例会</td><td>第11-13节</td>
    <td>审核通过</td><td>待审核</td><td>未撤销</td></tr></tbody></table>""",
])
ACTIVITY_HTML = "".join(
    f'<input id="field{code}" value="示例人员"><input id="field{code}SJHM">' for _, code, _ in ROLES
) + "".join(
    f'<input type="radio" name="field{code}" value="{v}">' for code, v in
    [("SFQTXY", 1), ("SFXWRY", 2), ("SFGAT", 2), ("SFYWJ", 2)]
) + f"""<input id="fieldQTXYRS"><input id="fieldQTXYSJXY"><p>北三301 {DAY}</p>
<button onclick="this.innerText='提交成功'">提交</button>"""


class BrowserTest(unittest.TestCase):
    def test_session_restart_and_forget(self):
        from qsc_live_better.portal import VPN
        with tempfile.TemporaryDirectory() as tmp:
            portal = Portal(Path(tmp), headless=True)
            try:
                portal.open("about:blank")
                portal.ctx.add_cookies([dict(name="example", value="test", url=host+"/", httpOnly=True)
                                        for host in (JX, VPN, ONE, "https://unrelated.example")])
                portal.close()
                saved = snapshot(Path(tmp) / "profile")
                self.assertNotIn(b"unrelated", read_snapshot(saved))
                if os.name == "nt":
                    self.assertNotIn(b"webvpn.zju.edu.cn", saved.read_bytes())
                else:
                    self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
                portal.open("about:blank")
                self.assertEqual(len(portal.ctx.cookies([JX+"/", VPN+"/", ONE+"/"])), 3)
                portal.ctx.clear_cookies()
                portal.checkpoint()
                self.assertFalse(saved.exists())
                portal.forget()
                self.assertFalse(saved.parent.exists())
            finally:
                portal.close()

    def test_other_building_seats_and_reuse(self):
        from dataclasses import replace
        from qsc_live_better.portal import VPN
        with tempfile.TemporaryDirectory() as tmp:
            portal = Portal(Path(tmp), headless=True)
            portal.rules = replace(portal.rules, building="西二教学楼", min_seats=101, max_seats=120)
            portal.loan_url = VPN+"/https/example/zypt/teacher/roomLoan"
            try:
                portal.open("about:blank")
                html = Path(__file__).with_name("cards.html").read_text()
                html = html.replace("北三", "西二").replace("北3", "西2").replace("数：80", "数：120")
                def offline(route):
                    if route.request.url == portal.loan_url:
                        route.fulfill(content_type="text/html; charset=utf-8", body=html)
                    elif route.request.url == VPN+"/search":
                        route.fulfill(body="ok")
                    else:
                        route.abort()
                portal.ctx.route("**/*", offline)
                self.assertEqual(portal.search(DAY), {"紫金港西2-101":120, "紫金港西2-102":120})
                page = portal.page
                portal.entry(vpn=True)
                self.assertIs(page, portal.page)
                self.assertEqual(len(portal.ctx.pages), 1)
                self.assertEqual(page.locator(".ant-form-item").nth(2).locator("input").evaluate_all(
                    "inputs=>inputs.map(i=>i.value)"), ["101","120"])
                self.assertEqual(portal.search(DAY, manual=True), {"紫金港西2-102":120})
                portal.prepare("紫金港西2-102", 120, PROFILE)
                self.assertEqual(page.locator("textarea").input_value(), PROFILE["details"])
            finally:
                portal.close()

    def test_portal(self):
        with tempfile.TemporaryDirectory() as tmp:
            portal = Portal(Path(tmp), headless=True)
            try:
                portal.open("about:blank")
                pages = {LOAN: LOAN_HTML, JX+"/rows": '<tr><td>北三301</td><td>45</td><td><button>借用</button></td></tr>',
                         ONE+"/infoplus/form/123/render": ACTIVITY_HTML}
                def offline(route):
                    if route.request.url in pages:
                        route.fulfill(content_type="text/html; charset=utf-8", body=pages[route.request.url])
                    else:
                        route.abort()
                portal.ctx.route("**/*", offline)
                portal.open()
                self.assertEqual(portal.search(DAY), {"北三301": 45})
                portal.prepare("北三301", 45, PROFILE)
                portal.advance()
                portal.activity(PROFILE)
                self.assertEqual(portal.page.locator("#fieldQTXYRS").input_value(), "15")
                for other in ("北三3010", "北三301A", "北三301-1"):
                    portal.page.locator("p").evaluate("(el, value) => el.textContent = value", f"{other} {DAY}")
                    with self.assertRaisesRegex(Pause, "日期与教室"):
                        portal.submit(DAY, "北三301")
                    self.assertEqual(portal.page.locator("button").inner_text(), "提交")
                portal.page.locator("p").evaluate("(el, value) => el.textContent = value", f"北三301 {DAY}")
                portal.submit(DAY, "北三301")
                self.assertEqual(portal.history(DAY, "北三301", "例会"), "审核中")
                pages[LOAN] = LOAN_HTML.replace("<td>待审核</td>", "<td>审核通过</td>")
                self.assertEqual(portal.history(DAY, "北三301", "例会"), "审核通过")
            finally:
                portal.close()

    def test_cards(self):
        with tempfile.TemporaryDirectory() as tmp:
            portal = Portal(Path(tmp), headless=True)
            try:
                portal.open("about:blank")
                def offline(route):
                    if route.request.url == LOAN:
                        route.fulfill(path=Path(__file__).with_name("cards.html"), content_type="text/html; charset=utf-8")
                    elif route.request.url == JX+"/search":
                        route.fulfill(body="ok")
                    else:
                        route.abort()
                portal.ctx.route("**/*", offline)
                portal.open()
                self.assertEqual(portal.search(DAY), {"紫金港北3-101":80, "紫金港北3-102":80})
                portal.prepare("紫金港北3-101", 80, PROFILE)
                self.assertEqual(portal.page.locator("textarea").input_value(), PROFILE["details"])
            finally:
                portal.close()

    def test_infoplus_duplicates_and_select2(self):
        self.exercise_infoplus(False)

    def test_infoplus_full_labels_and_resume(self):
        self.exercise_infoplus(True)

    def test_infoplus_single_exact_match_with_more_marker(self):
        self.exercise_infoplus(False, more=True)

    def infoplus_html(self, full_labels, more=False):
        html = f"""
            <p>{PROFILE["title"]} {PROFILE["details"]} {PROFILE["phone"]}</p>
            <p>{DAY} ~ {DAY} (第11-13节)</p>
            <div hidden><a class="command_button_content">提交</a></div>
            <div hidden><a>提交</a></div><p>紫金港北3-101 {DAY} 第11-13节</p>
            <a class="command_button_content" onclick="this.innerText='提交成功'"><nobr>提交</nobr></a>
            <script>
            function choose(box) {{
              const field=box.parentElement.previousElementSibling;
              const menu=document.createElement('div');
              menu.className='select2-dropdown';
              menu.innerHTML='<input class="select2-search__field"><div class="select2-results__option"></div>';
              document.body.appendChild(menu);
              const opt=menu.lastElementChild;
              const full = {str(full_labels).lower()};
              const more = {str(more).lower()};
              if(more && field.dataset.dept) {{
                opt.insertAdjacentHTML("afterend",'<div class="select2-results__option select2-results__option--load-more">load more…</div>');
              }}
              box.dataset.opens=String(Number(box.dataset.opens||0)+1);
              menu.firstChild.oninput=e=>{{
                if(!field.dataset.dept){{opt.textContent=e.target.value;return}}
                if(!full){{opt.textContent=e.target.value+'('+field.dataset.dept+')';return}}
                opt.classList.add("loading-results");
                opt.textContent="搜索中";
                setTimeout(()=>{{
                  opt.classList.remove("loading-results");
                  opt.innerHTML='<em>'+e.target.value+'</em>（'+field.dataset.dept+'）';
                  const extra=opt.cloneNode(true);
                  extra.textContent=e.target.value+'乙（'+field.dataset.dept+'）';
                  opt.before(extra);
                }},250);
              }};
              opt.onclick=()=>{{
                const text=full?opt.textContent:menu.firstChild.value;
                menu.remove();
                setTimeout(()=>field.add(new Option(text,'id',true,true)),full?300:0);
              }};
            }}
            </script>"""
        for key, code, _ in ROLES:
            unit = PROFILE[key+"Dept"]
            department = (f'<select class="select2-hidden-accessible" name="field{code}SZXY"><option></option></select>'
                          '<span class="select2"><span role="combobox" onclick="choose(this)">请选择</span></span>'
                          if more else f'<select name="field{code}SZXY"><option>{unit}</option></select>')
            html += f"""
                <select name="field{code}" class="select2-hidden-accessible" data-dept="{unit}"><option></option></select>
                <span class="select2"><span role="combobox" onclick="choose(this)">请选择</span></span>
                {department}
                <input name="field{code}SJHM">"""
        for code in ("SFQTXY","SFXWRY","SFGAT","SFYWJ"):
            for value in ("1","2"):
                html += f'<input type="radio" name="radioList-field{code}" value="{value}">'
        html += '<input name="fieldQTXYRS"><textarea name="fieldQTXYSJXY"></textarea>'
        return html

    def exercise_infoplus(self, full_labels, more=False):
        address = ONE+"/infoplus/form/123/render?theme=standard"
        html = self.infoplus_html(full_labels, more)
        with tempfile.TemporaryDirectory() as tmp:
            portal = Portal(Path(tmp), headless=True)
            try:
                portal.open("about:blank")
                portal.ctx.route("**/*", lambda route: route.fulfill(
                    content_type="text/html; charset=utf-8", body=html)
                    if route.request.url == address else route.abort())
                portal.reopen(address, DAY, "紫金港北3-101")
                portal.activity(PROFILE)
                page = portal.page
                self.assertTrue(page.locator('[name="radioList-fieldSFQTXY"][value="1"]').is_checked())
                self.assertEqual(page.locator('[name="fieldHDFZR"]').input_value(), "id")
                self.assertEqual(page.locator('[name="fieldQTXYSJXY"]').input_value(), PROFILE["college"])
                if more:
                    portal.verify_activity(PROFILE, "紫金港北3-101", DAY)
                    for key, code, _ in ROLES:
                        for suffix, name in (("", ""), ("SZXY", "Dept")):
                            shown = page.locator(f'select[name="field{code}{suffix}"] option:checked').inner_text()
                            self.assertEqual(shown, PROFILE[key+name])
                        self.assertEqual(page.locator(f'input[name="field{code}SJHM"]').input_value(), PROFILE[key+"Phone"])
                if full_labels:
                    portal.activity(PROFILE)
                    self.assertEqual(page.get_by_role("combobox").evaluate_all(
                        "els=>els.filter(e=>e.dataset.opens).map(e=>e.dataset.opens)"), ["1"]*3)
                    portal.verify_activity(PROFILE, "紫金港北3-101", DAY)
                self.assertEqual(page.locator(".command_button_content:visible").inner_text(), "提交")
                portal.submit(DAY, "紫金港北3-101")
            finally:
                portal.close()

    def test_two_mondays_with_receipts_left_open(self):
        """Use the real desk, portal and SQLite. Intercept every browser request."""
        start = datetime(2026, 12, 28, 15, tzinfo=BUSINESS_TIMEZONE)
        clock = self.enterContext(patch("qsc_live_better.desk.now", return_value=start))
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        desk = Desk(root, headless=True)
        portal = desk.portal
        self.addCleanup(desk.db.close)
        self.addCleanup(portal.close)
        portal.open("about:blank")
        cards = Path(__file__).with_name("cards.html").read_text(encoding="utf-8")
        # Keep a single candidate so the synthetic second form is deterministic.
        cards = cards.replace("n===2", "n===1")
        form = self.infoplus_html(full_labels=True).replace(
            "this.innerText='提交成功'", "fetch('/done',{method:'POST'}).then(()=>this.innerText='提交成功')")
        submitted = []
        queries = []

        def loan_page():
            dates = [DAY, *submitted]
            rows = "".join(
                f'<tr><td>紫金港北3-101</td><td>{day}</td><td>{day}</td><td>{PROFILE["title"]}</td>'
                '<td>第11-13节</td><td>审核通过</td><td>未撤销</td></tr>' for day in dates)
            navigation = f"""
                <button onclick="document.getElementById('records').hidden=false">借用记录</button>
                <section id="records" hidden><span>共 {len(dates)} 条</span>
                <table><thead><tr><th>教室名称</th><th>开始日期</th><th>结束日期</th>
                <th>借用事项全称</th><th>借用时间</th><th>终审状态</th><th>撤销状态</th></tr></thead>
                <tbody>{rows}</tbody></table></section>
                <button onclick="document.getElementById('filters').hidden=false">按日期节次借用</button>
                <section id="filters" hidden>"""
            content = cards.replace(DAY, target).replace(
                "<button>下一步", f"""<button onclick="location.href='{address}'">下一步""")
            return content.replace('<meta charset="utf-8">', navigation).replace("</html>", "</section></html>")

        def offline(route):
            url = route.request.url
            if url == LOAN:
                route.fulfill(content_type="text/html; charset=utf-8", body=loan_page())
            elif url == JX + "/search":
                queries.append(target)
                route.fulfill(body="ok")
            elif url == address:
                route.fulfill(content_type="text/html; charset=utf-8", body=form.replace(DAY, target))
            elif url == ONE + "/done" and route.request.method == "POST":
                submitted.append(target)
                route.fulfill(body="ok")
            else:
                route.abort()

        portal.ctx.route("**/*", offline)
        desk.act("save", {"data": PROFILE})
        desk.act("plan", {"plan": "auto", "authorize": "确认每周自动提交"})
        targets = ["2027-01-02", "2027-01-09"]
        for week, target in enumerate(targets):
            address = ONE + f"/infoplus/form/{week + 1}/render"
            clock.return_value = start + timedelta(weeks=week)
            desk.tick(clock.return_value)
            desk.tick(clock.return_value)
            self.assertEqual(submitted, targets[:week+1], desk.state()["events"])
            self.assertEqual(queries, submitted)
            self.assertEqual(desk.record(target)["state"], "已提交，待审核")
            receipt = portal.page
            clock.return_value += timedelta(hours=3)
            desk.tick(clock.return_value)
            self.assertEqual(desk.record(target)["state"], "审核通过")
            self.assertEqual(list(portal.active_forms()), [])
        # A submit button reappearing on the same tab makes it ambiguous again.
        receipt.evaluate("document.body.insertAdjacentHTML('beforeend','<button>提交</button>')")
        with self.assertRaisesRegex(Pause, "已有活动表单"):
            portal.check_open_forms()
        portal.page = receipt
        with self.assertRaisesRegex(Pause, "已有提交回执"):
            portal.submit(target, "紫金港北3-101")
        self.assertEqual(submitted, targets)

    def test_select2_preloaded_and_expired_session(self):
        from qsc_live_better.portal import Pause, select_info
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"))
            page = browser.new_page()
            page.set_content("""
              <select class="select2-hidden-accessible"><option></option></select>
              <span><span role="combobox" aria-expanded="false" class="select2-selection"
               onclick="this.setAttribute('aria-expanded','true');menu.hidden=!menu.hidden">展开</span></span>
              <div class="select2-dropdown" hidden id="menu">
              <input class="select2-search__field" oninput="this.dataset.typed='yes'">
              <div class="select2-results__option"
                onclick="document.querySelector('select').add(new Option(this.innerText,'uid',true,true));menu.hidden=true">示例人员（示例学院）</div>
              </div>
              <div class="overlay active"><div class="dialog_body">Your login has timed out. Relogin</div></div>
            """)
            field = page.locator("select")
            with self.assertRaisesRegex(Pause, "登录已过期"):
                select_info(field, "示例人员", "活动负责人", "示例学院")
            page.locator(".overlay").evaluate("e=>e.remove()")
            page.get_by_role("combobox").last.click()
            select_info(field, "示例人员", "活动负责人", "示例学院")
            self.assertEqual(field.input_value(), "uid")
            self.assertIsNone(page.locator("input").get_attribute("data-typed"))
            browser.close()

    def test_cached_results_and_retry(self):
        from unittest.mock import patch
        from qsc_live_better.portal import QueryTimeout, wait_query
        with tempfile.TemporaryDirectory() as tmp:
            portal = Portal(Path(tmp), headless=True)
            try:
                portal.open("about:blank")
                html = Path(__file__).with_name("cards.html").read_text().replace(
                    "fetch('/search').then(()=>render(1))",
                    "this.dataset.clicks=String(Number(this.dataset.clicks||0)+1);setTimeout(()=>render(1),1100)"
                ).replace('<button onclick="this.dataset.clicks',
                           '<button hidden>查 询</button><button id="go" onclick="this.dataset.clicks')
                portal.ctx.route("**/*", lambda route: route.fulfill(
                    content_type="text/html; charset=utf-8", body=html) if route.request.url == LOAN else route.abort())
                portal.open()
                attempts = []
                def once(page):
                    attempts.append(True)
                    if len(attempts) == 1:
                        raise QueryTimeout("temporary")
                    return wait_query(page)
                with patch("qsc_live_better.portal.wait_query", side_effect=once):
                    self.assertEqual(len(portal.search(DAY)), 2)
                self.assertEqual(len(attempts), 2)
                self.assertEqual(portal.page.locator("#go").get_attribute("data-clicks"), "1")
                self.assertFalse(portal.page.locator("#form").is_visible())
            finally:
                portal.close()

    def test_desk(self):
        with tempfile.TemporaryDirectory() as tmp, HTTPServer(("127.0.0.1", 0), Handler) as srv:
            srv.address = f"127.0.0.1:{srv.server_port}"
            # Handler uses the server thread's SQLite connection.
            def serve():
                srv.desk = Desk(Path(tmp), True)
                srv.desk.portal = Mock()
                try:
                    srv.serve_forever()
                finally:
                    srv.desk.db.close()
            worker = threading.Thread(target=serve, daemon=True)
            worker.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"))
                    page = browser.new_page()
                    page.set_default_timeout(6000)
                    page.goto("http://"+srv.address)
                    page.wait_for_selector("#rooms button.selected")
                    self.assertEqual(page.inner_text("#heroTitle"), "教室预约工作台")
                    self.assertNotIn("紫金港校区", page.inner_text(".hero"))
                    from datetime import date, timedelta
                    later = date.fromisoformat(page.input_value("#day")) + timedelta(days=7)
                    page.fill("#day", later.isoformat())
                    page.wait_for_selector("#rooms button.selected")
                    self.assertEqual(page.inner_text("#headline"), later.strftime("%Y / %m / %d"))
                    page.click("#shuffle")
                    page.click("#prepare")
                    page.wait_for_selector("#preview")
                    self.assertIn("未提交", page.inner_text("#preview"))
                    page.set_viewport_size({"width":375, "height":800})
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                    page.select_option("#building", label="研究生教育综合楼")
                    self.assertTrue(page.is_disabled("#prepare"))
                    page.fill("#min_seats", "115")
                    self.assertEqual(page.text_content("#heroSeats"), "")
                    page.fill("#max_seats", "125")
                    self.assertEqual(page.inner_text("#heroBuilding"), "研究生教育综合楼")
                    self.assertEqual(page.inner_text("#heroSeats"), "115–125 座")
                    page.click("#query")
                    page.wait_for_selector("#rooms button.selected")
                    self.assertIn("研究生教育综合楼", page.inner_text("#rooms"))
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                    page.reload()
                    page.wait_for_selector("#rooms button.selected")
                    self.assertEqual(page.input_value("#building"), "研究生教育综合楼")
                    self.assertEqual(page.input_value("#min_seats"), "115")
                    page.click("#defaults")
                    page.click("#saveFilters")
                    page.wait_for_selector("#saveFilters:disabled")
                    self.assertEqual(page.input_value("#building"), "北三教学楼")
                    self.assertEqual(page.input_value("#max_seats"), "100")
                    page.click("#live")
                    self.assertTrue(page.is_disabled("#prepare"))
                    page.click("#people")
                    for key, value in PROFILE.items():
                        page.fill(f'[name="{key}"]', value)
                    page.fill('[name="title"]', "地图学课程交流")
                    page.click("#profile .primary")
                    page.wait_for_selector("#work")
                    self.assertEqual(page.inner_text("#heroTitle"), "地图学课程交流")
                    page.click("#logs")
                    page.wait_for_selector("#events p")
                    self.assertNotIn(PROFILE["phone"], page.inner_text("#events"))
                    browser.close()
            finally:
                srv.shutdown()
                worker.join()
