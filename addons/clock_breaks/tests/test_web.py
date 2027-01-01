import base64
import io

from PIL import Image

from odoo.tests import HttpCase, JsonRpcException, tagged
from odoo.tools import mute_logger

from .common import BreakCase


@tagged("post_install", "-at_install")
class TestWeb(BreakCase, HttpCase):

    def ask(self, clock, route, **values):
        """One request at that time."""
        with self.clock(clock):
            return self.make_jsonrpc_request(route, values)

    def test_the_menu(self):
        """What the browser sends and gets, from clocking in to the end of the break."""
        self.authenticate("owen", "owenxxxx")
        self.assertEqual(self.ask("07:59", "/hr_attendance/attendance_user_data")["breaks"]["kinds"], ["meal", "rest"])
        with self.assertRaisesRegex(JsonRpcException, "UserError"), mute_logger("odoo.http"):
            self.ask("07:59", "/clock_breaks/press", want="meal")
        self.assertFalse(self.ask("08:00", "/hr_attendance/systray_check_in_out")["breaks"]["on"])
        answer = self.ask("12:00", "/clock_breaks/press", want="meal")
        self.assertEqual((answer["attendance_state"], answer["breaks"]["on"]["kind"], answer["breaks"]["on"]["minutes"]), ("checked_out", "meal", 30))
        self.assertEqual(self.ask("12:01", "/clock_breaks/press", want="meal")["breaks"]["on"], answer["breaks"]["on"], "the second tap changes nothing")
        with self.clock("12:02"):
            state = self.env["ir.http"].with_user(self.owen_user).lazy_session_info()["break_state"]
        self.assertEqual(state["on"]["kind"], "meal", "so that it counts at the top of the screen right away")
        answer = self.ask("12:30", "/clock_breaks/press", want="back")
        self.assertEqual((answer["attendance_state"], answer["breaks"]["on"], answer["break_over"]), ("checked_in", None, True))
        self.assertFalse(self.ask("14:00", "/clock_breaks/press", want="back")["break_over"], "an old page: no break has ended now, so nobody says how long it was")
        self.assertEqual(self.hours(), [("08:00", "12:00", True), ("12:30", False, False)])
        self.assertEqual(self.owen.attendance_ids.mapped("in_mode"), ["systray", "systray"])

    def test_a_picture_for_coming_back(self):
        """Odoo's "Take Pictures on Check-In": "I'm back" is one. Without a picture it counts too, and Odoo says so."""
        self.company.attendance_capture_check_in = True
        self.authenticate("owen", "owenxxxx")
        self.ask("08:00", "/hr_attendance/systray_check_in_out")
        self.assertFalse(self.ask("12:00", "/clock_breaks/press", want="meal")["notification"])
        self.assertEqual(self.ask("12:30", "/clock_breaks/press", want="back")["notification"]["type"], "warning")
        self.ask("14:00", "/clock_breaks/press", want="meal")
        picture = io.BytesIO()
        Image.new("RGB", (8, 8), "#155e6b").save(picture, "JPEG")
        answer = self.ask("14:30", "/clock_breaks/press", want="back", check_in_image=f"data:image/jpeg;base64,{base64.b64encode(picture.getvalue()).decode()}")
        self.assertEqual((answer["attendance_state"], answer["notification"]), ("checked_in", False))
        self.assertEqual(self.owen.attendance_ids.sorted("check_in").mapped(lambda one: bool(one.in_image)), [False, False, True])

    def test_without_a_login(self):
        with mute_logger("odoo.http"), self.assertRaises(JsonRpcException):
            self.make_jsonrpc_request("/clock_breaks/press", {"want": "meal"})
        if "clock.tablet" not in self.env:
            answer = self.url_open("/clock/tablet/breaks", json={"params": {}})
            self.assertNotIn("people", answer.text, "there is no tablet, so there is nothing to see")

    def test_the_tablet(self):
        """Theo has no login. He taps his name at the wall."""
        if "clock.tablet" not in self.env:
            self.skipTest("Tablet at the Wall isn't installed")
        place = self.env["clock.place"].create({"name": "Nursery", "point": "39.828, -98.579", "reach": 500, "unit": "feet", "tz": "America/Chicago", "company_id": self.company.id})
        tablet = self.env["clock.tablet"].create({"name": "Break room", "place_id": place.id})
        self.assertEqual(self.ask("07:00", "/clock/tablet/breaks"), {}, "not set up: nothing to see")
        self.opener.cookies.set("clock_tablet", tablet._new_key())
        self.theo.pin = "2468"
        theo = {"person": self.theo.id, "pin": "2468"}
        self.assertEqual(self.ask("07:01", "/clock/tablet/breaks")["people"][str(self.theo.id)], {"kinds": ["meal", "rest"], "back": False})
        self.ask("08:00", "/clock/tablet/press", want="in", **theo)
        self.assertIn("wrong", self.ask("12:00", "/clock/tablet/break", want="meal", **{**theo, "pin": "1111"}))
        answer = self.ask("12:01", "/clock/tablet/break", want="meal", **theo)
        self.assertEqual((answer["name"], answer["since"], answer["break_since"], answer["break_minutes"]), ("Theo Banks", False, "2026-10-14 17:01:00", 30))
        self.assertEqual(self.ask("12:02", "/clock/tablet/breaks")["on"][str(self.theo.id)]["kind"], "meal")
        self.assertEqual(self.ask("12:31", "/clock/tablet/break", want="back", **theo)["since"], "2026-10-14 17:31:00")
        self.assertEqual(self.ask("12:32", "/clock/tablet/breaks")["people"][str(self.theo.id)]["back"], "2026-10-14 17:31:00", "back since then, and not in since then")
        self.assertFalse(self.ask("12:33", "/clock/tablet/break", want="back", **theo)["break_since"], "the second tap ends no break")
        self.assertEqual(self.hours(self.theo), [("08:00", "12:01", True), ("12:31", False, False)])
        self.assertEqual(self.theo.attendance_ids.in_place_id, place, "at the tablet, nobody asks where they are")
        other = self.env["hr.employee"].create({"name": "Somebody else", "company_id": self.env.ref("base.main_company").id})
        with self.assertRaises(JsonRpcException), mute_logger("odoo.http"):
            self.ask("12:32", "/clock/tablet/break", person=other.id, want="meal")
