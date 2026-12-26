"""The school search button can appear before its filters finish rendering."""
import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path

from playwright.sync_api import sync_playwright
from qsc_live_better.portal import LOAN, JX, Portal, Pause, choose_date_tab, query_choice


class FilterTest(unittest.TestCase):
    def setUp(self):
        pw = self.enterContext(sync_playwright())
        browser = pw.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"))
        self.addCleanup(browser.close)
        self.page = browser.new_page()
        self.page.set_default_timeout(3000)

    def test_lazy_ant_with_hidden_input_and_spaced_label(self):
        html = Path(__file__).with_name("cards.html").read_text(encoding="utf-8")
        html = html.replace('<label title="教学楼">教学楼 :</label>',
                            '<div class="ant-form-item-label">教 学 楼：</div>')
        html = html.replace("<input readonly class=", "<input hidden readonly class=")
        # The second selector has no initial text. Model the visible Ant box
        # even when its search input is hidden.
        self.page.set_content('<style>.ant-select-selector{min-height:32px}</style>' + html)
        self.assertTrue(self.page.locator(".ant-select-selector").nth(1).is_visible())
        self.assertEqual(self.page.locator(".ant-select-selector input:visible").count(), 0)
        self.page.evaluate("""() => {
            const group = document.querySelector('.ant-form-item');
            group.hidden = true;
            setTimeout(() => group.hidden = false, 350);
        }""")
        query_choice(self.page, "教学楼", "北三教学楼")
        query_choice(self.page, "教室类型", "讲授型")
        self.assertEqual(self.page.locator('.ant-select-selection-item').all_inner_texts(),
                         ["北三教学楼", "讲授型教室"])

    def test_duplicate_filters_and_record_view_do_not_query(self):
        field = '<div class="ant-form-item"><label>教学楼</label><select><option>其他</option><option>北三教学楼</option></select></div>'
        self.page.set_content(field * 2)
        with self.assertRaisesRegex(Pause, "多个"):
            query_choice(self.page, "教学楼", "北三教学楼", timeout=0)
        self.assertEqual(self.page.locator("select").evaluate_all("xs => xs.map(x=>x.value)"), ["其他"]*2)
        self.page.set_content('<table><thead><tr><th>终审状态</th></tr></thead></table>')
        with self.assertRaisesRegex(Pause, "借用记录"):
            query_choice(self.page, "教学楼", "北三教学楼", timeout=0)
        self.page.set_content('<button>查询</button>')
        with self.assertRaisesRegex(Pause, "展开查房条件"):
            query_choice(self.page, "教学楼", "北三教学楼", timeout=0)

    def test_only_active_tab_is_used(self):
        self.page.set_content("""
          <button hidden>按日期节次借用</button>
          <button role="tab" aria-selected="true" onclick="this.textContent='重复点击'">
            <span>按日期节次借用</span>
          </button>""")
        choose_date_tab(self.page)
        self.assertEqual(self.page.get_by_role("tab").inner_text(), "按日期节次借用")
        self.page.set_content("<button>按日期节次借用</button>" * 2)
        with self.assertRaisesRegex(Pause, "多个"):
            choose_date_tab(self.page)


class DateSearchTest(unittest.TestCase):
    def test_switch_before_query_and_leave_manual_read_untouched(self):
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            portal = Portal(Path(tmp), headless=True)
            stack.callback(portal.close)  # Release Chromium's profile before deleting it on Windows.
            portal.open("about:blank")
            html = Path(__file__).with_name("cards.html").read_text(encoding="utf-8")
            html += """
              <script>
              const panel = document.createElement('section');
              while (document.body.firstChild) panel.appendChild(document.body.firstChild);
              panel.hidden = true;
              document.body.appendChild(panel);
              </script>
              <button id="old" onclick="this.textContent='点错了'">查询</button>
              <button id="mode" role="tab" aria-selected="false" onclick="
                this.dataset.count = String(Number(this.dataset.count || 0) + 1);
                this.setAttribute('aria-selected','true');
                setTimeout(() => {old.hidden = true; panel.hidden = false}, 280)
              ">按日期节次借用</button>"""
            def offline(route):
                if route.request.url == LOAN:
                    route.fulfill(content_type="text/html; charset=utf-8", body=html)
                elif route.request.url == JX+"/search":
                    route.fulfill(body="ok")
                else:
                    route.abort()
            portal.ctx.route("**/*", offline)
            self.assertEqual(len(portal.search("2026-12-26")), 2)
            self.assertEqual(len(portal.search("2026-12-26", manual=True)), 1)
            self.assertEqual(portal.page.locator("#old").text_content(), "查询")
            self.assertEqual(portal.page.locator("#mode").get_attribute("data-count"), "1")
            self.assertFalse(portal.page.locator("#form").is_visible())
