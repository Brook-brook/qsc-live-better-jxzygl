"""The school search button can appear before its filters finish rendering."""
import os
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright
from qsc_live_better.portal import Pause, query_choice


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
        self.page.set_content(html)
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
