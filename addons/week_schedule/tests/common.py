from datetime import timedelta

from odoo.tests import TransactionCase, new_test_user


class WeekCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.tz = "America/Chicago"
        cls.week = cls.env["week.schedule"]
        cls.shifts = cls.env[cls.week._shift_model()]
        cls.shifts.search([]).unlink()
        cls.env["week.usual"].search([]).unlink()
        cls.user = new_test_user(cls.env, "week_staff", groups="base.group_user")
        cls.owen, cls.lena = cls.env["hr.employee"].create([{"name": "Owen", "user_id": cls.user.id}, {"name": "Lena"}])
        today = cls.week._today()
        cls.monday = today - timedelta(days=today.weekday()) + timedelta(days=7)

    def shift(self, day=0, start=9, stop=17, people=None, **more):
        date = self.monday + timedelta(days=day)
        return self.shifts.create({"name": "Desk", "start": self.week._at(date, start), "stop": self.week._at(date, stop), "employee_ids": [(6, 0, people.ids if people else [])], **more})

    def usual(self, **more):
        return self.env["week.usual"].create({"employee_id": self.owen.id, "weekday": "1", "hour_from": 8, "hour_to": 12, "name": "Desk", **more})

    def made(self, usual):
        return self.shifts.search([("usual_id", "=", usual.id)], order="start")
