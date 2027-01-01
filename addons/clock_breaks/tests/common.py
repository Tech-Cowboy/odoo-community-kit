"""A nursery in the middle of the United States, in an Odoo as it comes: the company has no country and its time zone is UTC."""
from contextlib import contextmanager
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from odoo import fields
from odoo.tests import TransactionCase, new_test_user

CHICAGO = ZoneInfo("America/Chicago")


def at(clock, day="2026-10-14"):
    """A time in Chicago on a Wednesday in October, as Odoo keeps it."""
    return datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=CHICAGO).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


class BreakCase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create({"name": "Juniper Lane Nursery", "attendance_validation": "no_validation"})
        cls.company.tz = "UTC"
        cls.env.user.write({"company_ids": [(4, cls.company.id)], "company_id": cls.company.id})
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=cls.company.ids, tz=False))
        mine = {"company_id": cls.company.id, "tz": "America/Chicago"}
        own = "base.group_user,hr_attendance.group_hr_attendance_own"  # what every new user has
        cls.owen_user = new_test_user(cls.env, "owen", own, name="Owen Pryce", **mine)
        cls.lena_user = new_test_user(cls.env, "lena", own, name="Lena Marsh", **mine)
        cls.dana_user = new_test_user(cls.env, "dana", f"{own},hr_attendance.group_hr_attendance_manager", name="Dana Whitlock", **mine)
        hired = {"company_id": cls.company.id, "contract_date_start": "2026-01-01"}  # before that day Odoo takes all hours for overtime
        cls.owen, cls.lena, cls.dana, cls.theo = cls.env["hr.employee"].create([
            {"name": "Owen Pryce", "user_id": cls.owen_user.id, **hired},
            {"name": "Lena Marsh", "user_id": cls.lena_user.id, **hired},
            {"name": "Dana Whitlock", "user_id": cls.dana_user.id, **hired},
            {"name": "Theo Banks", **hired}])
        cls.Hours = cls.env["hr.attendance"]

    @contextmanager
    def clock(self, clock, day="2026-10-14"):
        """As if it were that time."""
        moment = at(clock, day)
        with patch.object(fields.Datetime, "now", lambda *_: moment):
            yield moment

    def tap(self, clock, want, who=None, day="2026-10-14"):
        """One tap at that time: "in" and "out" are Odoo's own button, the others are ours."""
        who = who or self.owen
        with self.clock(clock, day):
            if want in ("in", "out"):
                who._attendance_action_change({"mode": "systray"})
            else:
                who._break_press(want, {"mode": "systray"})
            who.invalidate_recordset()
        return who.last_attendance_id

    def hours(self, who=None):
        """[(came, left, went on a break)], by the clock on the wall"""
        def wall(moment):
            return moment and moment.replace(tzinfo=ZoneInfo("UTC")).astimezone(CHICAGO).strftime("%H:%M")
        found = self.Hours.search([("employee_id", "=", (who or self.owen).id)], order="check_in")
        return [(wall(one.check_in), wall(one.check_out), one.out_break) for one in found]

    def worked(self, who=None):
        found = self.Hours.search([("employee_id", "=", (who or self.owen).id)])
        return timedelta(hours=sum(found.mapped("worked_hours")))
