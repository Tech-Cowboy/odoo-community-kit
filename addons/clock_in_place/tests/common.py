"""A nursery in the middle of the United States, in an Odoo as it comes: the company has no country and its time zone is UTC."""
from odoo.tests import TransactionCase, new_test_user

CHICAGO = "America/Chicago"
AT_WORK = {"latitude": 39.8281, "longitude": -98.5792, "accuracy": 12}  # some 70 feet from the middle
AT_HOME = {"latitude": 39.826, "longitude": -98.613, "accuracy": 15}  # 1.8 miles west


class ClockCase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create({"name": "Juniper Lane Nursery", "attendance_validation": "no_validation"})
        cls.env.user.write({"company_ids": [(4, cls.company.id)], "company_id": cls.company.id})
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=cls.company.ids))
        cls.nursery = cls.env["clock.place"].create({"name": "Nursery", "point": "39.828, -98.579", "reach": 500, "unit": "feet", "tz": CHICAGO})
        mine = {"company_id": cls.company.id}
        own = "base.group_user,hr_attendance.group_hr_attendance_own"  # what every new user has
        cls.owen_user = new_test_user(cls.env, "owen", own, name="Owen Pryce", **mine)
        cls.dana_user = new_test_user(cls.env, "dana", f"{own},hr_attendance.group_hr_attendance_manager", name="Dana Whitlock", **mine)
        cls.hired = {**mine, "contract_date_start": "2026-01-01"}  # before that day Odoo takes all hours for overtime, and never cuts a long day in two
        cls.owen, cls.dana, cls.theo = cls.env["hr.employee"].create([
            {"name": "Owen Pryce", "user_id": cls.owen_user.id, "attendance_manager_id": cls.dana_user.id, **cls.hired},
            {"name": "Dana Whitlock", "user_id": cls.dana_user.id, **cls.hired},
            {"name": "Theo Banks", "clock_anywhere": True, **cls.hired}])

    def press(self, spot=None, who=None, **told):
        """The button of the clock, as the browser sends it."""
        who = who or self.owen
        who._attendance_action_change({"mode": "systray", "clock_spot": spot or {}, **told})
        who.invalidate_recordset()
        return who.last_attendance_id
