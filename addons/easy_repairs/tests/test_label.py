"""The labels: the right address in the code, and where it leads."""
import base64
import io
import re

from PIL import Image

from odoo.tests import HttpCase, tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestLabel(Nursery, HttpCase):
    def test_address(self):
        self.env["ir.config_parameter"].set_str("web.base.url", "https://nursery.example")
        self.assertEqual(self.pump._label_address(), f"https://nursery.example/fix/{self.pump.id}")

    def test_sheets(self):
        things = self.env["maintenance.equipment"].create([{"name": f"Thing {number}", "technician_user_id": False} for number in range(13)])
        sheets = things._label_sheets(things)
        self.assertEqual([[len(row) for row in sheet] for sheet in sheets], [[2, 2, 2, 2, 2], [2, 1]])
        page = self.env["ir.actions.report"].with_user(self.lena)._render_qweb_html("easy_repairs.labels", things.ids)[0].decode()
        self.assertEqual(page.count("data:image/png;base64,"), 13)
        self.assertIn("Thing 12", page)
        self.assertFalse(re.findall(r'(?:src|href)="(?!data:)[^"]*"', page), "styles from outside would move the labels on the sheet")

    def test_scan(self):
        """Not logged in: first the login, which knows where to go on. Then the page, with this machine."""
        self.env["ir.config_parameter"].set_str("web.base.url", self.base_url())
        answer = self.url_open(f"/fix/{self.pump.id}", allow_redirects=False)
        self.assertEqual(answer.status_code, 303)
        self.assertIn("/web/login?redirect=", answer.headers["Location"])
        self.assertIn(f"fix%2F{self.pump.id}", answer.headers["Location"])
        self.authenticate(self.lena.login, self.lena.login)
        answer = self.url_open(f"/fix/{self.pump.id}", allow_redirects=False)
        self.assertTrue(answer.headers["Location"].endswith(f"/odoo/easy-repairs/{self.pump.id}"))

    def test_code_has_sharp_edges(self):
        """Only black and white, without soft grey lines between the squares."""
        kind, data = self.pump._label_code().split(",")
        self.assertEqual(kind, "data:image/png;base64")
        self.assertEqual(len(Image.open(io.BytesIO(base64.b64decode(data))).convert("L").getcolors()), 2)

    def test_button_on_the_machine(self):
        action = self.pump.with_user(self.lena).easy_report_this()
        self.assertEqual((action["tag"], action["params"]), ("easy_repairs.page", {"thing": self.pump.id}))
