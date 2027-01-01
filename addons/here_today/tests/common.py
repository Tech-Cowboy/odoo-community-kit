"""A nursery in the middle of the United States, in an Odoo as it comes: the company has no country and its time zone is UTC."""
from contextlib import contextmanager
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from odoo import fields
from odoo.tests import new_test_user

CHICAGO, UTC = ZoneInfo("America/Chicago"), ZoneInfo("UTC")
WEDNESDAY = "2026-10-14"


def at(clock, day=WEDNESDAY):
    """A time in Chicago, as Odoo keeps it."""
    return datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=CHICAGO).astimezone(UTC).replace(tzinfo=None)


class HereMixin:

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create({"name": "Juniper Lane Nursery", "attendance_validation": "no_validation"})
        cls.company.tz = "UTC"
        cls.env.user.write({"company_ids": [(4, cls.company.id)], "company_id": cls.company.id})
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=cls.company.ids, tz=False, skip_time_rules=True))
        mine, own = {"company_id": cls.company.id, "tz": CHICAGO.key}, "base.group_user,hr_attendance.group_hr_attendance_own"
        cls.owen_user = new_test_user(cls.env, "owen", own, name="Owen Pryce", **mine)
        cls.priya_user = new_test_user(cls.env, "priya", f"{own},hr_attendance.group_hr_attendance_officer", name="Priya Nand", **mine)
        cls.dana_user = new_test_user(cls.env, "dana", f"{own},hr_attendance.group_hr_attendance_manager", name="Dana Whitlock", **mine)
        cls.day_hours = cls.hours_from("Day", 8, 16.5)
        hired = {"company_id": cls.company.id, "contract_date_start": "2026-01-01", "tz": CHICAGO.key, "resource_calendar_id": cls.day_hours.id}
        cls.owen, cls.priya, cls.dana, cls.lena, cls.theo = cls.env["hr.employee"].create([
            {"name": "Owen Pryce", "user_id": cls.owen_user.id, **hired},
            {"name": "Priya Nand", "user_id": cls.priya_user.id, **hired},
            {"name": "Dana Whitlock", "user_id": cls.dana_user.id, **hired},
            {"name": "Lena Marsh", "mobile_phone": "(312) 555-0123", **hired},
            {"name": "Theo Banks", **hired}])

    @classmethod
    def hours_from(cls, name, start, stop, days=5):
        return cls.env["resource.calendar"].create({"name": name, "company_id": cls.company.id, "attendance_ids": [(5, 0, 0)] + [
            (0, 0, {"dayofweek": str(day), "hour_from": start, "hour_to": stop} if stop else {"dayofweek": str(day), "duration_hours": start}) for day in range(days)]})

    @contextmanager
    def clock(self, clock, day=WEDNESDAY):
        """As if it were that time."""
        moment = at(clock, day)
        with patch.object(fields.Datetime, "now", lambda *_: moment):
            yield moment

    def work(self, who, start, stop=None, day=WEDNESDAY, last_day=None):
        return self.env["hr.attendance"].create({"employee_id": who.id, "check_in": at(start, day), "check_out": at(stop, last_day or day) if stop else False})

    def leave(self, who, day=WEDNESDAY, unit="day", **more):
        """Approved time off."""
        kind = self.env["hr.work.entry.type"].create({"name": "Doctor", "code": f"DOC{unit}", "request_unit": unit, "requires_allocation": False, "count_as": "absence"})
        return self.env["hr.leave"].with_context(leave_fast_create=True, leave_skip_state_check=True).create({
            "employee_id": who.id, "work_entry_type_id": kind.id, "request_date_from": day, "request_date_to": day, "state": "validate", "name": "Root canal", **more})

    def page(self, clock, user=None, day=WEDNESDAY):
        with self.clock(clock, day):
            return self.env["here.today"].with_user(user or self.dana_user).load()

    def states(self, clock, user=None, day=WEDNESDAY):
        """{first name: where they are}"""
        return {one["name"].split()[0]: one["state"] for one in self.page(clock, user, day)["people"]}

    def row(self, who, clock, user=None, day=WEDNESDAY):
        return next((one for one in self.page(clock, user, day)["people"] if one["id"] == who.id), None)
