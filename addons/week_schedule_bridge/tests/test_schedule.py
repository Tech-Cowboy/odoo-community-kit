from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestSchedule(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.users"]._bridge_company()
        cls.user = new_test_user(cls.env, "owen_week", groups="base.group_user", company_id=cls.company.id, company_ids=[(6, 0, cls.company.ids)])
        cls.owen = cls.env["hr.employee"].create({"name": "Owen Pryce", "company_id": cls.company.id, "user_id": cls.user.id})
        cls.shifts = cls.env["staff.shift"]

    def shift(self, days, start, stop, **more):
        day = fields.Datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=days)
        return self.shifts.create({"name": "Greenhouse", "start": day + timedelta(hours=start), "stop": day + timedelta(hours=stop), **more})

    def test_nobody_signs_up_for_two_shifts_at_once(self):
        first, second, later = (self.shift(3, *hours, is_open=True) for hours in ((9, 13), (12, 15), (13, 17)))
        first.with_user(self.user).action_take()
        with self.assertRaisesRegex(UserError, "already have Greenhouse"):
            second.with_user(self.user).action_take()
        later.with_user(self.user).action_take()  # it starts when the first one ends
        self.assertEqual((first | later).employee_ids, self.owen)
        self.assertFalse(second.employee_ids)

    def test_a_week_that_is_over_keeps_who_worked(self):
        past, coming = self.shift(-7, 9, 13, employee_ids=[(4, self.owen.id)]), self.shift(7, 9, 13, employee_ids=[(4, self.owen.id)])
        self.owen.action_archive()
        self.env.invalidate_all()
        self.assertEqual((past.employee_ids, past.open_spots, coming.open_spots), (self.owen, 0, 1))

    def test_the_usual_week_of_another_company_stays_out_of_it(self):
        west = self.env["res.company"].create({"name": "Juniper Lane West"})
        ben = self.env["hr.employee"].create({"name": "Theo Banks", "company_id": west.id})
        there = self.shifts.search([])
        line = {"weekday": "1", "hour_from": 8, "hour_to": 12, "name": "Loading"}
        usual = self.env["week.usual"].create({**line, "employee_id": ben.id})
        usual._cron_fill()
        self.assertEqual(self.shifts.search([("name", "=", "Loading")]), self.shifts)
        self.env["week.usual"].create({**line, "employee_id": self.owen.id})
        self.assertTrue(self.shifts.search([("name", "=", "Loading")]) - there, "that of the own company is filled in")
