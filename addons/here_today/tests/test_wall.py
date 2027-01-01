"""The screen on the wall: no login, so nothing on it but first names."""
import re

from odoo.tests import HttpCase, JsonRpcException, tagged

from .common import CHICAGO, HereMixin


@tagged("post_install", "-at_install")
class TestWall(HereMixin, HttpCase):

    def setUp(self):
        super().setUp()
        self.authenticate(None, None)
        self.work(self.owen, "07:55")
        self.work(self.lena, "08:00")
        self.leave(self.theo)
        self.address = self.env["here.today"].with_user(self.dana_user).with_context(tz=CHICAGO.key).wall("new")

    def now(self, address=None, clock="09:00"):
        with self.clock(clock):
            return self.make_jsonrpc_request(f"{address or self.address}/now", {})

    def test_the_page(self):
        self.company.name = "Juniper </script><b>Lane"
        page = self.url_open(self.address)
        self.assertEqual(page.status_code, 200)
        self.assertEqual((page.headers["X-Robots-Tag"], page.headers["Referrer-Policy"], page.headers["Cache-Control"]), ("noindex, nofollow", "no-referrer", "no-store"))
        self.assertNotIn("</script><b>", page.text, "a name is never code")
        self.assertIn('"tz": "America/Chicago"', page.text, "the company is on UTC, the wall is not")
        self.assertNotIn("Owen", page.text)

    def test_only_first_names(self):
        self.env["hr.employee"].create({"name": "Owen Alder", "company_id": self.company.id, "contract_date_start": "2026-01-01", "resource_calendar_id": self.day_hours.id})
        people = self.now()["people"]
        self.assertEqual({one["name"]: one["state"] for one in people}, {
            "Owen P.": "here", "Lena": "here", "Theo": "off", "Dana": "expected", "Priya": "expected", "Owen A.": "expected"})
        self.assertEqual({key for one in people for key in one}, {"name", "state"})
        self.assertNotIn("Dana", str(self.now(clock="17:00")), "who didn't come at all is nobody else's business")

    def test_what_is_not_an_address(self):
        """An empty or a wrong key opens nothing, also not the company that has none."""
        self.env["res.company"].create({"name": "Without a screen"})
        for key in ("False", "None", "0", "x" * 32, self.address.rsplit("/", 1)[1][:-1], self.address.rsplit("/", 1)[1].swapcase()):
            self.assertEqual(self.url_open(f"/here/{key}").status_code, 404, key)
            self.assertEqual(self.now(f"/here/{key}"), {"gone": True})

    def test_a_new_address(self):
        new = self.env["here.today"].with_user(self.dana_user).wall("new")
        self.assertEqual((self.now(), self.url_open(self.address).status_code), ({"gone": True}, 404), "the old one is worth nothing")
        self.assertIn("people", self.now(new))
        self.env["here.today"].with_user(self.dana_user).wall("off")
        self.assertEqual(self.now(new), {"gone": True})

    def test_its_style(self):
        """A mistake in one of the files would leave black letters on white, and no error anywhere."""
        css = re.search(r'href="(/web/assets/[^"]*assets_wall[^"]*\.css)"', self.url_open(self.address).text).group(1)
        text = self.url_open(css).text
        self.assertNotIn("css_error_message", text)
        self.assertIn(".o_wall_sides", text)

    def test_the_page_itself_needs_a_login(self):
        with self.assertRaises(JsonRpcException):
            self.make_jsonrpc_request("/web/dataset/call_kw/here.today/load", {"model": "here.today", "method": "load", "args": [], "kwargs": {}})
