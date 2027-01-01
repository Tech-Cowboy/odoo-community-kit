"""The labels: the right address in the code, and where it leads."""
import re

from odoo.exceptions import AccessError
from odoo.tests import HttpCase, new_test_user, tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestLabel(Nursery, HttpCase):
    def test_address(self):
        self.env["ir.config_parameter"].set_str("web.base.url", "https://nursery.example")
        self.assertEqual(self.soil._label_address(), f"https://nursery.example/supply/{self.soil.id}")

    def test_sheets(self):
        things = self.env["product.product"].browse([self.supply(f"Thing {number}", self.bag, self.shed).id for number in range(13)])
        sheets = things._label_sheets(things)
        self.assertEqual([[len(row) for row in sheet] for sheet in sheets], [[2, 2, 2, 2, 2], [2, 1]])
        reports = self.env["ir.actions.report"].with_user(self.owen)
        page = reports._render_qweb_html("easy_supplies.labels", things.ids)[0].decode()
        self.assertEqual((page.count("data:image/png;base64,"), page.count("Potting shed")), (13, 13))
        self.assertIn("Thing 12", page)
        self.assertFalse(re.findall(r'(?:src|href)="(?!data:)[^"]*"', page), "styles from outside would move the labels on the sheet")
        self.assertEqual(reports._render_qweb_html("easy_supplies.label_one", self.soil.ids)[0].decode().count("data:image/png;base64,"), 1)

    def test_not_what_is_sold(self):
        rose = self.supply("Rose", self.bag, self.shed, is_supply=False)
        page = self.env["ir.actions.report"].with_user(self.owen)._render_qweb_html("easy_supplies.labels", (self.soil | rose).ids)[0].decode()
        self.assertNotIn("Rose", page)
        visitor = new_test_user(self.env, "visitor@example.com", "base.group_portal", email="visitor@example.com")
        with self.assertRaises(AccessError):
            self.soil.with_user(visitor)._label_sheets(self.soil.with_user(visitor))

    def test_scan(self):
        """Not logged in: first the login, which knows where to go on. Then the page, with this supply."""
        self.env["ir.config_parameter"].set_str("web.base.url", self.base_url())
        answer = self.url_open(f"/supply/{self.soil.id}", allow_redirects=False)
        self.assertEqual(answer.status_code, 303)
        self.assertIn("/web/login?redirect=", answer.headers["Location"])
        self.authenticate(self.owen.login, self.owen.login)
        answer = self.url_open(f"/supply/{self.soil.id}", allow_redirects=False)
        self.assertTrue(answer.headers["Location"].endswith(f"/odoo/supplies/{self.soil.id}"))
