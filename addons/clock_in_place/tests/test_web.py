from odoo.tests import HttpCase, JsonRpcException, tagged
from odoo.tools import mute_logger

from .common import AT_HOME, AT_WORK, ClockCase

PRESS = "/hr_attendance/systray_check_in_out"


@tagged("post_install", "-at_install")
class TestWeb(ClockCase, HttpCase):
    """The same through the front door: what a browser can send, and what comes back."""

    @mute_logger("odoo.http")  # what is refused here is refused on purpose
    def ask(self, route, **params):
        """The whole answer, also if it is an error."""
        return self.url_open(route, json={"jsonrpc": "2.0", "params": params}).json()

    def test_the_button(self):
        self.authenticate("owen", "owenxxxx")
        self.assertTrue(self.ask("/hr_attendance/attendance_user_data")["result"]["clock_asks"])
        no = self.ask(PRESS, **AT_HOME, want="in")["error"]["data"]
        self.assertEqual(no["context"], {"clock_why": "away", "clock_far": "1.8 miles", "clock_place": "Nursery"})
        self.assertEqual(self.ask(PRESS)["error"]["data"]["context"], {"clock_why": "unknown"})
        self.assertFalse(self.owen.attendance_ids)
        answer = self.ask(PRESS, **AT_WORK, want="in")["result"]
        self.assertEqual((answer["attendance_state"], answer["clock_words"]), ("checked_in", "Nursery, 70 feet"))
        self.assertFalse({"latitude", "longitude"} & {name for name in answer if answer[name]})

    def test_pressed_twice(self):
        """The internet was slow, so somebody pressed again. The second press doesn't clock them out."""
        self.authenticate("owen", "owenxxxx")
        for _press in range(2):
            self.assertEqual(self.ask(PRESS, **AT_WORK, want="in")["result"]["attendance_state"], "checked_in")
        self.assertEqual(len(self.owen.attendance_ids), 1)
        for _press in range(2):
            self.assertEqual(self.ask(PRESS, **AT_WORK, want="out")["result"]["attendance_state"], "checked_out")

    def test_the_driver(self):
        self.owen.clock_anywhere = True
        self.authenticate("owen", "owenxxxx")
        self.assertFalse(self.ask("/hr_attendance/attendance_user_data")["result"]["clock_asks"])
        self.assertEqual(self.ask(PRESS)["result"]["clock_words"], "May clock in anywhere")

    @mute_logger("odoo.http")
    def test_no_way_around(self):
        """The function behind the button is out of reach, and so are the fields it fills."""
        self.authenticate("owen", "owenxxxx")
        for model, method, args in (
            ("hr.employee", "_attendance_action_change", [[self.owen.id], {"mode": "systray"}]),
            ("hr.employee", "_clock_say", [[self.owen.id], "2026-03-02 14:00:00", "2026-03-02 22:00:00", ""]),
            ("hr.attendance", "create", [{"employee_id": self.owen.id, "check_in": "2026-03-02 14:00:00"}]),
            ("res.users", "write", [[self.owen_user.id], {"employee_ids": [(1, self.owen.id, {"clock_anywhere": True})]}]),
            ("hr.employee", "write", [[self.owen.id], {"clock_anywhere": True}]),
        ):
            with self.assertRaises(JsonRpcException, msg=f"{model}.{method}"):
                self.make_jsonrpc_request(f"/web/dataset/call_kw/{model}/{method}", {"model": model, "method": method, "args": args, "kwargs": {}})
        self.env.invalidate_all()
        self.assertFalse(self.owen.attendance_ids or self.owen.clock_anywhere)
        hours = self.press(AT_WORK)
        for vals in ({"worked_hours": 9.5}, {"source_attendance_id": hours.id}, {"work_entry_type_id": hours.work_entry_type_id.id}, {"break_duration": 0}):
            with self.assertRaises(JsonRpcException, msg=str(vals)):
                self.make_jsonrpc_request("/web/dataset/call_kw", {"model": "hr.attendance", "method": "write", "args": [hours.ids, vals], "kwargs": {}})

    def test_kiosk_of_odoo(self):
        """Whoever has the address of Odoo's kiosk can open it at home. It only works at work now, too."""
        token = self.company.attendance_kiosk_key
        self.assertIn("error", self.ask("/hr_attendance/manual_selection", token=token, employee_id=self.owen.id, pin_code=False))
        self.assertIn("error", self.ask("/hr_attendance/manual_selection", token=token, employee_id=self.owen.id, pin_code=False, **AT_HOME))
        self.assertFalse(self.owen.attendance_ids)
        self.ask("/hr_attendance/manual_selection", token=token, employee_id=self.owen.id, pin_code=False, **AT_WORK)
        self.assertEqual(self.owen.attendance_ids.in_words, "Nursery, 70 feet")
        self.owen.barcode = "041000"
        self.assertIn("error", self.ask("/hr_attendance/attendance_barcode_scanned", token=token, barcode="041000", **AT_HOME))
        self.ask("/hr_attendance/attendance_barcode_scanned", token=token, barcode="041000", **AT_WORK)
        self.env.invalidate_all()
        self.assertTrue(self.owen.attendance_ids.check_out)
