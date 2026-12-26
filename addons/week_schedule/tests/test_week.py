from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from .common import WeekCase


@tagged("post_install", "-at_install")
class TestWeek(WeekCase):
    def test_usual_week_fills_four_weeks(self):
        usual = self.usual()
        made = self.made(usual)
        self.assertIn(len(made), (3, 4))  # today may be that day, and over
        self.assertTrue(all(self.week._local(shift.start).strftime("%a %H:%M") == "Tue 08:00" for shift in made))
        usual._cron_fill()
        self.assertEqual(self.made(usual), made, "nothing twice")

    def test_changes_by_hand_stay(self):
        usual = self.usual()
        moved, deleted, *_rest = self.made(usual)
        moved.start += timedelta(hours=1)
        day = deleted.usual_day
        deleted.unlink()
        usual.hour_to = 13
        self.assertIn(moved, self.made(usual))
        self.assertEqual(self.week._local(moved.stop).hour, 12)
        self.assertNotIn(day, self.made(usual).mapped("usual_day"))
        self.assertEqual(self.week._local(self.made(usual)[-1].stop).hour, 13)
        usual.unlink()
        self.assertTrue(moved.exists(), "what a manager changed is theirs")
        self.assertFalse(self.shifts.search([("employee_ids", "in", self.owen.ids), ("id", "!=", moved.id)]))

    def test_usual_week_only_once(self):
        self.usual()
        with self.assertRaises(ValidationError):
            self.usual(hour_from=11, hour_to=15)

    def test_usual_week_leaves_out_who_is_busy(self):
        self.shift(1, 9, 11, self.owen)
        self.assertNotIn(self.monday + timedelta(days=1), self.made(self.usual()).mapped("usual_day"))

    def test_copy_week(self):
        self.shift(0, people=self.owen, note="Keys")
        self.shift(2, needed=2)
        busy = self.shift(3, people=self.lena)
        self.shift(10, 10, 12, self.lena)  # she has something else a week later
        first = self.monday + timedelta(days=7)
        answer = self.week.copy_week(str(first))
        copied = self.shifts.browse(answer["ids"])
        self.assertEqual(len(copied), 3)
        self.assertEqual(copied[0].employee_ids, self.owen)
        self.assertEqual(copied[0].note, "Keys")
        self.assertEqual(self.week._local(copied[0].start).date(), first)
        self.assertFalse(copied.filtered(lambda one: one.start.date() == busy.start.date() + timedelta(days=7)).employee_ids)
        self.assertEqual(len(answer["left"]), 1)
        self.assertFalse(self.week.copy_week(str(first))["ids"], "a second press adds nothing")
        copied[1].write({"start": copied[1].start + timedelta(days=2), "stop": copied[1].stop + timedelta(days=2)})
        self.assertFalse(self.week.copy_week(str(first))["ids"], "one that was moved is not copied again")
        again = copied[1].copy()
        self.assertFalse(again.copied_from)
        self.week.take_back(answer["ids"])
        self.assertFalse(copied.exists())
        self.assertEqual(len(self.week.copy_week(str(first))["ids"]), 3, "after Undo it starts from the beginning")

    def test_nothing_is_copied_into_a_week_that_is_over(self):
        self.shift(-21, people=self.owen)
        self.assertEqual(self.week.copy_week(str(self.monday - timedelta(days=14))), {"ids": [], "left": [], "why": "over"})
        self.assertEqual(self.week.copy_week(str(self.monday + timedelta(days=70)))["why"], "empty")
        self.shift(70, people=self.owen)
        later = str(self.monday + timedelta(days=77))
        self.assertEqual(len(self.week.copy_week(later)["ids"]), 1)
        self.assertEqual(self.week.copy_week(later)["why"], "there")

    def test_copy_keeps_the_hour_when_the_clocks_change(self):
        year = self.week._today().year + 1
        march = fields.Date.to_date(f"{year}-03-01")
        change = march + timedelta(days=(6 - march.weekday()) % 7 + 7)  # the second Sunday
        before = change - timedelta(days=3)
        self.shifts.create({"name": "Desk", "start": self.week._at(before, 9), "stop": self.week._at(before, 17)})
        copied = self.shifts.browse(self.week.copy_week(str(self.week._week_of(before + timedelta(days=7))))["ids"])
        self.assertEqual(self.week._local(copied.start).hour, 9)

    def test_check_says_what_is_in_the_way(self):
        shift = self.shift(0, people=self.owen)
        for day in (1, 2, 3, 4):
            self.shift(day, people=self.owen)
        words = self.week.check(self.owen.id, str(shift.start), str(shift.stop))
        self.assertEqual(len(words), 2)
        self.assertIn("already has Desk", words[0])
        self.assertIn("48 hours", words[1])
        self.assertFalse(self.week.check(self.owen.id, str(shift.start), str(shift.stop), shift.id), "moving it does not count it twice")
        rows = {row["name"]: row for row in self.week.people(str(shift.start), str(shift.stop))}
        self.assertTrue(rows["Owen"]["why"])
        self.assertFalse(rows["Lena"]["why"])

    def test_time_off(self):
        if "hr.leave" not in self.env:
            self.skipTest("Time Off is not installed")
        kind = self.env["hr.work.entry.type"].search([("requires_allocation", "=", False), ("request_unit", "=", "day")], limit=1)
        day = self.monday + timedelta(days=1)
        leave = self.env["hr.leave"].create({"employee_id": self.owen.id, "work_entry_type_id": kind.id, "request_date_from": day, "request_date_to": day})
        if leave.state != "validate":
            leave.sudo().action_approve()
        self.assertIn("off", self.week.check(self.owen.id, str(self.week._at(day, 6)), str(self.week._at(day, 8)))[0])
        self.assertNotIn(day, self.made(self.usual()).mapped("usual_day"))

    def test_put_keeps_who_signed_up_meanwhile(self):
        shift = self.shift(0, is_open=True)
        shift.with_user(self.user).action_take()
        self.week.put(shift.id, self.lena.ids, [])
        self.assertEqual(shift.employee_ids, self.owen | self.lena)
        self.assertEqual(shift.needed, 2)

    def test_add(self):
        days = [str(self.monday), str(self.monday + timedelta(days=2))]
        ids = self.week.add({"name": "Desk", "days": days, "hour_from": 9.5, "hour_to": 12, "needed": 2})
        self.assertEqual([self.week._local(shift.start).strftime("%H:%M") for shift in self.shifts.browse(ids)], ["09:30", "09:30"])
        weekly = {"name": "Desk", "hour_from": 13, "hour_to": 15, "person": self.lena.id, "weekly": True}
        self.assertEqual(self.week.add({**weekly, "days": days}), {"first": False})
        self.assertEqual(self.env["week.usual"].search_count([("employee_id", "=", self.lena.id)]), 2)
        self.assertEqual(self.week.kinds()[0]["name"], "Desk")
        later = str(self.monday + timedelta(days=50))
        self.assertEqual(self.week.add({**weekly, "days": [later]}), {"first": later}, "not on the schedule yet")

    def test_a_night_shift_ends_the_next_day(self):
        night = {"name": "Night", "days": [str(self.monday)], "hour_from": 22, "hour_to": 6}
        shift = self.shifts.browse(self.week.add(night))
        self.assertEqual([self.week._local(moment).strftime("%a %H:%M") for moment in (shift.start, shift.stop)], ["Mon 22:00", "Tue 06:00"])
        for wrong in ({"hour_to": 22}, {"hour_to": 30}, {"person": self.lena.id, "weekly": True}):
            with self.assertRaises(UserError):
                self.week.add({**night, **wrong})

    def test_a_manager_somewhere_else_works_by_the_clock_of_the_company(self):
        """What they type, what is checked and what they are shown is one and the same time."""
        self.user.write({"tz": "Asia/Tokyo", "group_ids": [(4, self.env.ref("hr.group_hr_user").id)]})
        week = self.week.with_user(self.user).with_context(tz="Asia/Tokyo")
        self.assertEqual(week.clock(), "America/Chicago")
        shift = week.env[self.shifts._name].browse(week.add({"name": "Desk", "days": [str(self.monday)], "hour_from": 9, "hour_to": 17, "person": self.lena.id}))
        self.assertEqual((self.week._local(shift.start).strftime("%a %H:%M"), shift.clock), ("Mon 09:00", "America/Chicago"))
        self.assertIn("9:00", week.check(self.lena.id, str(shift.start), str(shift.stop))[0])
        self.assertEqual([(row["from"], row["to"]) for row in week.kinds()], [("09:00", "17:00")])
        self.assertEqual(len(week.page(str(self.monday), 1)["shifts"]), 1)

    def test_a_company_that_never_set_its_clock(self):
        """A new Odoo has the company on UTC. Eight o'clock is still the planner's eight o'clock, at night too."""
        self.env.company.tz = "UTC"
        self.env.user.tz = "America/Denver"
        week = self.week.with_context(tz=False)
        shift = self.shifts.browse(week.add({"name": "Desk", "days": [str(self.monday)], "hour_from": 8, "hour_to": 12}))
        self.assertIn(shift.start.hour, (14, 15))
        usual = self.env["week.usual"].with_context(tz=False).create({"employee_id": self.lena.id, "weekday": "2", "hour_from": 8, "hour_to": 12, "name": "Desk"})
        self.assertEqual(usual.tz, "America/Denver")
        made = self.made(usual)
        made[-1].with_context(from_usual=True).unlink()
        night = usual.with_user(self.env.ref("base.user_root")).with_context(tz=False)
        night.env.user.tz = False
        night._cron_fill()
        self.assertEqual(len(self.made(usual)), len(made))
        self.assertTrue(all(one.start.hour in (14, 15) for one in self.made(usual)))
        self.assertEqual(night.env["week.schedule"]._zone().key, "America/Denver")

    def test_staff_only_sign_up(self):
        shift, staff = self.shift(0, is_open=True), self.week.with_user(self.user)
        self.assertFalse(staff.page(str(self.monday))["boss"])
        self.assertTrue(staff.page(str(self.monday))["shifts"][0]["can_take"])
        shift.with_user(self.user).action_take()
        self.assertEqual(shift.employee_ids, self.owen)
        with self.assertRaises(UserError):
            shift.with_user(self.user).action_take()
        shift.with_user(self.user).action_drop()
        self.assertFalse(shift.employee_ids)
        for call in (lambda: staff.copy_week(str(self.monday)), staff.usual, staff.kinds, lambda: staff.put(shift.id, [], []), lambda: staff.take_back(shift.ids),
                     lambda: staff.people(str(shift.start), str(shift.stop)), lambda: staff.drop_usual(1), lambda: shift.with_user(self.user).write({"name": "x"})):
            with self.assertRaises(AccessError):
                call()

    def test_the_view(self):
        shift = self.shift(0, people=self.owen, needed=2)
        data = self.shifts.timebar_read([("id", "=", shift.id)], ["employee_ids"], {"name": {}}, str(shift.start), str(shift.stop), empty_rows=True)
        self.assertEqual(data["records"][0]["__keys"][0], [False, self.owen.id])
        self.assertEqual(data["groups"][0][0]["name"], "Nobody yet")
