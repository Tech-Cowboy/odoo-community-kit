"""Together with the other packages for the clock, each of them only if it's installed."""
from datetime import timedelta
from random import Random

from odoo.exceptions import UserError
from odoo.tests import tagged

from ..models import rules
from .common import BreakCase, at


@tagged("post_install", "-at_install")
class TestWithOthers(BreakCase):

    def test_only_at_work(self):
        """"Clock in at Work" asks where the phone is, for a break as for everything else on the clock."""
        if "clock.place" not in self.env:
            self.skipTest("Clock in at Work isn't installed")
        self.env["clock.place"].create({"name": "Nursery", "point": "39.828, -98.579", "reach": 500, "unit": "feet", "tz": "America/Chicago", "company_id": self.company.id})
        here = {"mode": "systray", "clock_spot": {"latitude": 39.8281, "longitude": -98.5792, "accuracy": 12}}
        away = {"mode": "systray", "clock_spot": {"latitude": 39.826, "longitude": -98.613, "accuracy": 15}}
        with self.clock("08:00"):
            self.owen._attendance_action_change(here)
            self.owen.invalidate_recordset()
        with self.clock("12:00"):
            with self.assertRaises(UserError):
                self.owen._break_press("meal", away)
            self.owen._break_press("meal", here)
        with self.clock("12:30"):
            with self.assertRaises(UserError):
                self.owen._break_press("back", away)
            self.owen._break_press("back", here)
        entries = self.Hours.search([("employee_id", "=", self.owen.id)], order="check_in")
        self.assertEqual((entries[0].out_break, entries[0].out_where, entries[1].in_where), (True, "here", "here"))
        # Nobody types in a mark of their own.
        with self.assertRaises(UserError):
            entries[1].with_user(self.owen_user).out_break = True

    def test_the_pay_sheet(self):
        """The break is not paid, also not in the pay sheet, and with the rule that asks for meal breaks it counts as one."""
        if "pay.sheet" not in self.env:
            self.skipTest("Pay Sheets isn't installed")
        for clock, want in (("08:00", "in"), ("10:00", "rest"), ("10:10", "back"), ("12:00", "meal"), ("12:30", "back"), ("16:30", "out")):
            self.tap(clock, want)
        sheet = self.env["pay.sheet"].create({"first": "2026-10-11", "last": "2026-10-17", "company_id": self.company.id})
        self.assertEqual((round(sheet.worked_hours, 2), round(sheet.overtime_hours, 2)), (8, 0))

    def test_the_pay_sheet_never_disagrees(self):
        """With the rule for meal breaks, each is worth an hour of pay. So a day that costs one has a mark on the page Breaks as well, to the
        second, and a break that is long enough here is long enough there."""
        if "pay.sheet" not in self.env:
            self.skipTest("Pay Sheets isn't installed")
        self.company.pay_rule = "california"
        days = {
            "2026-10-12": ("short", 1, ("08:00:00", "12:04:50"), ("12:34:10", "16:30:00")),  # 29 minutes and 20 seconds, from 12:04 to 12:34 on the wall
            "2026-10-13": ("late", 1, ("08:00:00", "13:00:30"), ("13:30:30", "16:30:00")),  # half a minute too late
            "2026-10-14": ("", 0, ("08:00:00", "12:04:50"), ("12:34:50", "16:30:00")),
            "2026-10-15": ("", 0, ("08:00:00", "13:00:00"), ("13:30:00", "16:30:00")),
            "2026-10-16": ("missed", 1, ("08:00:00", "14:00:30")),
        }
        self.Hours.with_context(skip_time_rules=True).create([
            {"employee_id": self.owen.id, "check_in": at(came, day), "check_out": at(left, day)} for day, (_mark, _costs, *times) in days.items() for came, left in times])
        sheet = self.env["pay.sheet"].create({"first": "2026-10-11", "last": "2026-10-17", "company_id": self.company.id})
        with self.clock("20:00", "2026-10-16"):
            page = self.env["clock.breaks"].with_user(self.dana_user).with_context(allowed_company_ids=self.company.ids).load()
        marks = {day: cell["mark"] for day, cell in page["people"][0]["days"].items()}
        premiums = {day: sum(issue["day"] == day and issue["kind"] in ("meal_missed", "meal_late") for issue in sheet.issues) for day in days}
        self.assertEqual(marks, {day: mark for day, (mark, *_more) in days.items()})
        self.assertEqual(premiums, {day: costs for day, (_mark, costs, *_times) in days.items()})
        self.assertEqual(sum(cell["work"] for cell in page["people"][0]["days"].values()), sum(sum(parts[:3]) for parts in sheet.line_ids.days.values()))

    def test_the_pay_sheet_never_disagrees_whatever_the_day(self):
        """Three thousand made-up days with odd seconds, many of them exactly at the limit."""
        if "pay.sheet" not in self.env:
            self.skipTest("Pay Sheets isn't installed")
        from odoo.addons.pay_sheets.models import hours as pay
        from odoo.addons.pay_sheets.models.working_out import PREMIUMS
        dice, limit, least, premiums = Random(23), timedelta(hours=5), timedelta(minutes=30), 0
        for _number in range(3000):
            moment, times = at("06:00") + timedelta(seconds=dice.randrange(3600)), []
            for _part in range(dice.randrange(1, 5)):
                left = moment + timedelta(seconds=dice.choice((17999, 18000, 18001, 18030, dice.randrange(600, 25000))))
                times.append((moment, left, dice.choice((0, 0, 0, 0.25, 0.5))))
                moment = left + timedelta(seconds=dice.choice((1799, 1800, 1801, dice.randrange(6, 10000))))
            found = pay.meal_breaks([pay.Stretch(came, left, typed * 60) for came, left, typed in times])
            mark = rules.judge([rules.Stretch(came, left, timedelta(hours=typed)) for came, left, typed in times], moment, limit, least)
            if set(found) & set(PREMIUMS):
                premiums += 1
                self.assertTrue(mark, f"{found}, and no mark: {times}")
        self.assertGreater(premiums, 500)

    def test_the_schedule(self):
        """The reminder and the breaks don't need a plan, and don't mind one."""
        if "week.shift" not in self.env:
            self.skipTest("Week Schedule isn't installed")
        self.env["week.shift"].create({"name": "Greenhouse", "start": at("08:00"), "stop": at("16:30"), "employee_ids": self.owen.ids, "company_id": self.company.id})
        self.tap("08:00", "in")
        self.tap("12:00", "meal")
        with self.clock("12:10"):
            self.assertTrue(self.owen._breaks_now())
