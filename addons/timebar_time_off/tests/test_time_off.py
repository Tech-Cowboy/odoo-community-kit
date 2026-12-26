from odoo.tests import TransactionCase, tagged

from odoo.addons.web_timebar.tests.common import check_ends


@tagged("post_install", "-at_install")
class TestTimeOff(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.owen = cls.env["hr.employee"].create({"name": "Owen Pryce"})

    def leave(self, unit, **more):
        kind = self.env["hr.work.entry.type"].create({"name": f"By the {unit}", "code": f"TB{unit}", "requires_allocation": False, "leave_validation_type": "no_validation", "request_unit": unit})
        leave = self.env["hr.leave"].create({"employee_id": self.owen.id, "work_entry_type_id": kind.id, "request_date_from": "2027-03-08", "request_date_to": "2027-03-10", **more})
        leave.state = "confirm"  # Odoo refuses to move what is approved already
        return leave

    def test_days(self):
        check_ends(self, self.leave("day"), "request_date_from", "request_date_to", "2027-03-04", "2027-03-12")

    def test_half_days(self):
        """From noon on, until noon: pulling one end changes the day, not the half of it."""
        leave = self.leave("half_day", request_date_from_period="pm", request_date_to_period="am")
        check_ends(self, leave, "request_date_from", "request_date_to", "2027-03-04", "2027-03-12")
        self.assertEqual((leave.request_date_from_period, leave.request_date_to_period), ("pm", "am"))

    def test_hours(self):
        leave = self.leave("hour", request_hour_from=10, request_hour_to=12)
        times = (leave.date_from, leave.date_to)
        check_ends(self, leave, "request_date_from", "request_date_to", "2027-03-04", "2027-03-12")
        self.assertEqual((leave.request_hour_from, leave.request_hour_to, leave.date_from, leave.date_to), (10, 12, *times))

    def test_comes_off_cleanly(self):
        action = self.env.ref("hr_holidays.hr_leave_action_action_approve_department")
        self.assertIn("timebar", action.view_mode)
        self.env.ref("timebar_time_off.leave_timebar").unlink()
        self.assertEqual(action.view_mode, "list,kanban,form,calendar,activity")
