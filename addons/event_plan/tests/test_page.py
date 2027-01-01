import json
import re
from datetime import timedelta

from odoo.tests import HttpCase, tagged
from odoo.tools import mute_logger

from ..clock import now
from .common import PlanCase


@tagged("post_install", "-at_install")
class TestPageWithoutLogin(HttpCase, PlanCase):

    def setUp(self):
        super().setUp()
        self.event = self.make_event(ahead=0)
        begin = now()
        self.event.write({"date_begin": begin - timedelta(hours=1), "date_end": begin + timedelta(hours=3)})
        lines = self.env["event.plan.moment"].with_user(self.dana)
        lines.create([{"event_id": self.event.id, "start": begin - timedelta(minutes=10), "minutes": 30, "name": "Talk </script><b>loud</b>", "who": "Owen"},
                      {"event_id": self.event.id, "start": begin, "name": "Safe is under the desk", "note": "Code 47-11 for the door", "team_only": True}])
        self.env["event.plan.partner"].create({
            "event_id": self.event.id, "name": "The Porch Band", "person": "Cal Reyes", "phone": "555-0118", "note": "Wants cash"})
        self.env["event.plan.cost"].create({"event_id": self.event.id, "name": "Band", "planned": 987.65})  # with a point: seconds on the page could hold any other number
        self.key = self.new_key()

    def new_key(self):
        self.Plan.new_link(self.event.id)
        return self.env["event.plan.link"].search([("event_id", "=", self.event.id)]).key

    def test_what_stands_on_it(self):
        self.assertGreaterEqual(len(self.key), 24)
        answer = self.url_open(f"/event-day/{self.key}")
        self.assertEqual(answer.status_code, 200)
        data = json.loads(re.search(r'<script type="application/json" id="day">(.*?)</script>', answer.text, re.S)[1])
        self.assertEqual([line["name"] for line in data["lines"]], ["Talk </script><b>loud</b>"], "What people write can't break out of the data")
        self.assertNotIn("<b>loud", answer.text)
        self.assertIn(f"<title>{self.event.name}</title>", answer.text)
        for secret in ("Safe is", "47-11", "555-0118", "Cal Reyes", "cash", "987.65", "Porch"):
            self.assertNotIn(secret, answer.text)
        self.assertEqual(self.url_open(f"/event-day/{self.key}/now").json()["lines"], data["lines"])

    def test_a_phone_that_speaks_another_language(self):
        """German isn't installed here. The page then comes in English, and doesn't fail."""
        answer = self.url_open(f"/event-day/{self.key}", headers={"Accept-Language": "de-DE,de;q=0.9"})
        self.assertEqual(answer.status_code, 200)
        self.assertIn("Tap your name", answer.text)

    def test_headers(self):
        for path in (f"/event-day/{self.key}", f"/event-day/{self.key}/now", "/event-day/wrong"):
            headers = self.url_open(path).headers
            self.assertEqual(headers["X-Robots-Tag"], "noindex, nofollow", path)
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(headers["Referrer-Policy"], "no-referrer")
            self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
            self.assertNotIn("session_id", headers.get("Set-Cookie", ""), "No cookie for somebody who only looks")
        self.assertIn('<meta name="robots" content="noindex, nofollow"', self.url_open(f"/event-day/{self.key}").text)
        self.assertNotIn("inline", self.url_open("/event-day/wrong").headers["Content-Security-Policy"])

    def closed(self, key):
        page, data = self.url_open(f"/event-day/{key}"), self.url_open(f"/event-day/{key}/now")
        self.assertNotIn(self.event.name, page.text)
        self.assertEqual(data.status_code, page.status_code)
        return page.status_code == 404

    def test_a_new_link_makes_the_old_one_useless(self):
        old, new = self.key, self.new_key()
        self.assertNotEqual(old, new)
        self.assertTrue(self.closed(old))
        self.assertEqual(self.url_open(f"/event-day/{new}").status_code, 200)
        self.Plan.stop_link(self.event.id)
        self.assertTrue(self.closed(new))

    def test_wrong_keys(self):
        for key in ("x", "0", "False", self.key[:-1], self.key + "x", self.key.swapcase(), "%25", str(self.event.id),
                    self.key + "%00", "%00" * 24, self.key[:-1] + "%F0%9F%8C%B1", self.key + "%0A"):
            self.assertTrue(self.closed(key), key)
        self.assertIn("<title>This page is closed</title>", self.url_open("/event-day/x").text)
        self.assertEqual(self.url_open("/event-day/x/now").json(), {"gone": True}, "The page only believes this answer, not any other 404")

    def test_it_stops_some_days_after_the_event(self):
        self.event.write({"date_begin": now() - timedelta(days=4), "date_end": now() - timedelta(days=2, hours=23)})
        self.assertEqual(self.url_open(f"/event-day/{self.key}").status_code, 200)
        self.event.write({"date_end": now() - timedelta(days=3, minutes=1)})
        self.assertTrue(self.closed(self.key))
        self.assertFalse(self.Plan.load(self.event.id)["day"]["link"]["open"])

    def test_in_the_archive_or_deleted(self):
        self.event.active = False
        self.assertTrue(self.closed(self.key))
        self.event.active = True
        self.assertEqual(self.url_open(f"/event-day/{self.key}").status_code, 200)
        name = self.event.name
        self.event.with_user(self.eva).unlink()
        self.assertEqual(self.url_open(f"/event-day/{self.key}").status_code, 404)
        self.assertTrue(name)

    def test_cancelled_says_so_and_nothing_else(self):
        self.event.kanban_state = "cancel"
        data = self.url_open(f"/event-day/{self.key}/now").json()
        self.assertEqual((data["cancelled"], data["lines"]), (True, []))

    def test_the_sheet_with_the_code(self):
        self.authenticate("dana", "dana")
        page = self.url_open(f"/event-day/code/{self.event.id}")
        self.assertEqual(page.status_code, 200)
        self.assertIn(f"<title>{self.event.name}</title>", page.text)
        self.assertIn("data:image/svg+xml;base64,", page.text)
        self.assertIn(self.key, page.text)
        self.Plan.stop_link(self.event.id)
        self.assertEqual(self.url_open(f"/event-day/code/{self.event.id}").status_code, 404)

    def test_the_address_in_the_link(self):
        """Right after the installation Odoo thinks it lives at localhost. Then the link takes the address at which the planner has the page open."""
        self.authenticate("dana", "dana")
        settings = self.env["ir.config_parameter"].sudo()

        def ask(path, host=None, **more):
            # The cookie once more by hand: under another name of the server it would stay at home.
            headers = {"Content-Type": "application/json", **({"Host": host} if host else {})}
            return self.url_open(path, headers=headers, cookies={"session_id": self.session.sid}, **more)

        def link(host=None):
            asked = {"model": "event.plan", "method": "load", "args": [self.event.id], "kwargs": {}}
            return ask("/web/dataset/call_kw", host, data=json.dumps({"params": asked})).json()["result"]["day"]["link"]

        for nowhere in ("http://localhost:8099", "http://127.0.0.1:8069", "http://[::1]:8069"):
            settings.set_str("web.base.url", nowhere)
            here, shop = link(), link("192.168.1.20:8069")
            self.assertEqual((here["url"], here["address"]), (f"{self.base_url()}/event-day/{self.key}", "here"), "Tried on one computer: the page says that phones can't open it")
            self.assertEqual((shop["url"], shop["address"]), (f"http://192.168.1.20:8069/event-day/{self.key}", "guessed"), "And says which address it took")
            self.assertEqual(settings.get_str("web.base.url"), nowhere, "What a request claims is never kept")
        settings.set_str("web.base.url", "https://odoo.juniperlane.example")
        for host in (None, "somewhere.else.example"):
            self.assertEqual((link(host)["url"], link(host)["address"]), (f"https://odoo.juniperlane.example/event-day/{self.key}", "set"), "What somebody set counts")
            sheet = ask(f"/event-day/code/{self.event.id}", host).text
            self.assertIn("https://odoo.juniperlane.example/event-day/", sheet, "The sheet says it in words, too")
            self.assertNotIn("somewhere.else", sheet)

    def test_the_sheet_is_not_for_everybody(self):
        self.authenticate("owen", "owen")
        with mute_logger("odoo.http"):
            page = self.url_open(f"/event-day/code/{self.event.id}")
        self.assertNotEqual(page.status_code, 200)
        self.assertNotIn(self.key, page.text)
        self.authenticate(None, None)
        self.assertNotIn(self.key, self.url_open(f"/event-day/code/{self.event.id}").text)

    def test_nobody_logged_in_finds_nothing_else(self):
        for method in ("load", "overview", "_for_everybody"):
            asked = {"model": "event.plan", "method": method, "args": [self.event.id] if method != "overview" else [], "kwargs": {}}
            answer = self.url_open("/web/dataset/call_kw", data=json.dumps({"params": asked}), headers={"Content-Type": "application/json"})
            self.assertIn("error", answer.json(), method)

    def test_style_and_script_are_fetched_again_after_an_update(self):
        page = self.url_open(f"/event-day/{self.key}").text
        for name in ("day.css", "day.js"):
            address = re.search(rf'/event_plan/static/day/{re.escape(name)}\?v=\w+', page)[0]
            self.assertEqual(self.url_open(address).status_code, 200)
