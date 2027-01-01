"""The usual week changes what is there instead of making it anew, and people who are off or have left do not stay on it."""
from datetime import timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from ..models.shift import BY_HAND
from .common import WeekCase


@tagged("post_install", "-at_install")
class TestUsual(WeekCase):
    def texts(self, shifts):
        return [self.week._local(shift.start).strftime("%a %H:%M") for shift in shifts]

    def off(self, person, day, approve=True):
        kind = self.env["hr.work.entry.type"].search([("requires_allocation", "=", False), ("request_unit", "=", "day")], limit=1)
        leave = self.env["hr.leave"].create({"employee_id": person.id, "work_entry_type_id": kind.id, "request_date_from": day, "request_date_to": day})
        if approve and leave.state != "validate":
            leave.sudo().action_approve()
        elif not approve and leave.state == "validate":  # a kind that nobody has to approve
            leave.sudo().state = "confirm"
        return leave

    def test_the_same_shifts_are_changed(self):
        usual = self.usual(weekday="3")
        made, model, written = self.made(usual), type(self.shifts), []
        self.assertGreaterEqual(len(made), 3)
        write = model.write

        def spy(records, vals):
            written.append(set(vals))
            return write(records, vals)

        def change(**vals):
            written.clear()
            with patch.object(model, "write", spy):
                usual.write(vals)
            self.assertEqual(self.made(usual), made, "no new shift, and none less")
            return set().union(*written) & BY_HAND  # another package may write fields of its own along with them

        self.assertFalse(change(until=self.monday + timedelta(days=60)), "nothing to change on any of them")
        self.assertEqual(change(note="Keys"), {"note"})
        self.assertEqual(set(made.mapped("note")), {"Keys"})
        self.assertEqual(change(hour_from=9), {"start"})
        self.assertEqual(set(self.texts(made)), {"Thu 09:00"})
        self.assertEqual(change(employee_id=self.lena.id), {"employee_ids"})
        self.assertEqual(made.employee_ids, self.lena)
        self.assertFalse(any(made.mapped("by_hand")))
        written.clear()
        with patch.object(model, "write", spy):
            usual._cron_fill()
        self.assertFalse(written, "a night on which nothing changed")

    def test_another_weekday_moves_them(self):
        usual, last = self.usual(weekday="3"), self.week._today() + timedelta(days=27)
        coming = self.made(usual).filtered(lambda one: self.monday < one.usual_day < last)  # the day after the last one isn't filled in yet
        usual.weekday = "4"
        self.assertEqual(coming.exists(), coming)
        self.assertEqual(set(self.texts(self.made(usual))), {"Fri 08:00"})
        self.assertEqual({one.usual_day.weekday() for one in self.made(usual)}, {4})

    def test_whoever_touched_one_keeps_it(self):
        usual = self.usual(weekday="3")
        *_some, touched, last = self.made(usual)
        touched.start -= timedelta(hours=1)
        usual.write({"hour_from": 10, "note": "Keys"})
        self.assertEqual((self.texts(touched), touched.note), (["Thu 07:00"], False))
        self.assertEqual((self.texts(last), last.note), (["Thu 10:00"], "Keys"))
        usual.hour_to = 15
        other = self.shift(0, 13, 14, self.owen)
        other.write({"start": last.start + timedelta(hours=5), "stop": last.start + timedelta(hours=6)})  # 3 to 4 PM
        usual.hour_to = 16
        self.assertFalse(last.exists(), "there is something else at the new time, so it is left out")

    def test_a_shorter_time_takes_the_rest_out(self):
        usual = self.usual(weekday="3")
        made = self.made(usual)
        usual.until = made[1].usual_day
        self.assertEqual(self.made(usual), made[:2])
        usual.until = False
        self.assertEqual(len(self.made(usual)), len(made))

    def test_hours_of_the_lines_that_count_today(self):
        today = self.week._today()
        self.usual(until=today - timedelta(days=1), weekday="2")
        self.usual(weekday="2", since=today, hour_to=16)
        self.usual(weekday="2", since=today + timedelta(days=30), hour_from=18, hour_to=20)
        row = next(row for row in self.week.usual()["people"] if row["id"] == self.owen.id)
        self.assertEqual((row["hours"], len(row["usual"])), (8, 3))

    def test_time_off_approved_later(self):
        if "hr.leave" not in self.env:
            self.skipTest("Time Off is not installed")
        usual = self.usual(weekday="3")
        first, second, third = self.made(usual)[-3:]
        self.shift(0, people=self.owen)
        third.note = "Mine"  # a manager has touched this one
        leave = self.off(self.owen, second.usual_day)
        self.off(self.owen, third.usual_day)
        self.off(self.owen, first.usual_day, approve=False)
        usual._cron_fill()
        self.assertEqual((second.employee_ids, second.open_spots), (self.env["hr.employee"], 1), "still there, for somebody else")
        self.assertEqual((first.employee_ids, third.employee_ids), (self.owen, self.owen))
        usual.note = "Keys"
        self.assertEqual((second.note, second.employee_ids), ("Keys", self.env["hr.employee"]))
        leave.sudo().action_refuse()
        usual._cron_fill()
        self.assertEqual((second.employee_ids, second.open_spots), (self.owen, 0), "back again when the time off is not taken")

    def test_people_who_leave(self):
        usual = self.usual(weekday="3")
        by_hand, both = self.shift(1, people=self.owen), self.shift(2, people=self.owen | self.lena, needed=2)
        past = self.shift(-14, people=self.owen)
        coming = self.made(usual) | by_hand
        self.owen.action_archive()
        self.assertFalse(coming.employee_ids)
        self.assertEqual(set(coming.mapped("open_spots")), {1})
        self.assertEqual((both.employee_ids, both.open_spots), (self.lena, 1))
        self.assertIn(by_hand, self.shifts.search([("open_spots", ">", 0)]))
        past.invalidate_recordset()
        self.assertEqual((past.employee_ids, past.open_spots), (self.owen, 0), "who worked then stays")
        usual._cron_fill()
        self.assertFalse(self.made(usual).employee_ids)
        self.owen.action_unarchive()
        usual._cron_fill()
        self.assertEqual(self.made(usual).employee_ids, self.owen)
        self.assertFalse(by_hand.employee_ids)
        made = self.made(usual)
        self.lena.unlink()
        self.assertEqual(both.open_spots, 2)
        self.owen.unlink()
        self.assertEqual(set(made.exists().mapped("open_spots")), {1})

    def test_who_left_before_this_version(self):
        shift = self.shift(1, people=self.lena)
        self.env.flush_all()
        self.env.cr.execute("UPDATE hr_employee SET active = false WHERE id = %s", [self.lena.id])
        self.env.invalidate_all()
        self.env["week.usual"]._cron_fill()
        self.assertEqual((shift.employee_ids, shift.open_spots), (self.env["hr.employee"], 1))

    def test_the_night_the_clocks_go_forward(self):
        """Two to three on that Sunday is no time at all. It must not keep everybody else's week from being filled in."""
        with freeze_time("2027-02-20 12:00:00"):
            night, day = self.usual(weekday="6", hour_from=2, hour_to=3, since="2027-04-01"), self.usual(weekday="6", employee_id=self.lena.id, since="2027-04-01")
            (night | day).write({"since": False})
            self.assertEqual([str(one.usual_day) for one in self.made(night)], ["2027-02-21", "2027-02-28", "2027-03-07"])
            self.assertIn(fields.Date.to_date("2027-03-14"), self.made(day).mapped("usual_day"))
            sunday = self.week._week_of(fields.Date.to_date("2027-03-14"))
            self.shifts.create({"name": "Night", "start": self.week._at(fields.Date.to_date("2027-03-07"), 2), "stop": self.week._at(fields.Date.to_date("2027-03-07"), 3)})
            answer = self.week.copy_week(str(sunday))
            self.assertFalse(answer["ids"])
            self.assertIn("Night", answer["left"][0])

    def test_no_two_shifts_at_the_same_time(self):
        first, second, later = self.shift(0, is_open=True), self.shift(0, 12, 15, is_open=True), self.shift(0, 17, 19, is_open=True)
        first.with_user(self.user).action_take()
        with self.assertRaisesRegex(UserError, "already have Desk"):
            second.with_user(self.user).action_take()
        later.with_user(self.user).action_take()  # it starts when the other one ends
        self.assertEqual((first | later).employee_ids, self.owen)
        self.assertFalse(second.employee_ids)
        if "hr.leave" in self.env:
            shift, asked = self.shift(1, is_open=True), self.shift(2, is_open=True)
            self.off(self.owen, self.monday + timedelta(days=1))
            self.off(self.owen, self.monday + timedelta(days=2), approve=False)
            with self.assertRaisesRegex(UserError, "are off"):
                shift.with_user(self.user).action_take()
            with self.assertRaisesRegex(UserError, "asked for time off"):
                asked.with_user(self.user).action_take()

    def test_what_a_manager_gives_is_not_given_back(self):
        shift = self.shift(0, is_open=True)
        mine = shift.with_user(self.user)
        mine.action_take()
        self.assertTrue(mine.can_drop)
        self.week.put(shift.id, [], self.owen.ids)
        self.week.put(shift.id, self.owen.ids, [])
        self.assertEqual(shift.employee_ids, self.owen)
        self.assertFalse(mine.can_drop)
        with self.assertRaises(UserError):
            mine.action_drop()
