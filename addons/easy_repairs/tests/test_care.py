"""Regular care comes up again: at the same time by the clock on the wall, after today, and once."""
from datetime import datetime
from zoneinfo import ZoneInfo

from freezegun import freeze_time

from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import Nursery

CHICAGO = ZoneInfo("America/Chicago")


@tagged("post_install", "-at_install")
class TestCare(Nursery):
    def care(self, day, hour=8, every=1, unit="week", **values):
        """Something regular that is due on this day, at this hour by the clock in Chicago."""
        start = datetime.fromisoformat(day).replace(hour=hour, tzinfo=CHICAGO).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
        return self.env["maintenance.request"].with_user(self.dana).create({
            "name": "Check the filter", "equipment_id": self.pump.id, "maintenance_team_id": self.team.id, "maintenance_type": "preventive",
            "recurring_maintenance": True, "repeat_interval": every, "repeat_unit": unit, "schedule_date": start, **values,
        })

    def local(self, request):
        return request.schedule_date.replace(tzinfo=ZoneInfo("UTC")).astimezone(CHICAGO).strftime("%Y-%m-%d %H:%M")

    def done(self, request, moment):
        """Owen presses "Done" at this moment (UTC). The next one."""
        with freeze_time(moment):
            request.with_user(self.owen).easy_done()
        return request.next_id

    def test_the_clock_and_not_the_sun(self):
        """The clocks change on March 8 and on November 1, 2026. 8 in the morning stays 8 in the morning."""
        self.assertEqual(self.local(self.done(self.care("2026-03-04"), "2026-03-04 15:00")), "2026-03-11 08:00")
        self.assertEqual(self.local(self.done(self.care("2026-10-28"), "2026-10-28 15:00")), "2026-11-04 08:00")

    def test_the_companys_zone_goes_first(self):
        if "tz" not in self.env.company._fields:
            self.skipTest("Without the Employees app a company has no time zone")
        self.env.company.tz = "America/Chicago"
        self.owen.tz = "Asia/Tokyo"
        self.assertEqual(self.local(self.done(self.care("2026-03-04"), "2026-03-04 15:00")), "2026-03-11 08:00")

    def test_nothing_piles_up(self):
        """Nobody read the temperature for five days. That is one late card, and after it comes tomorrow."""
        following = self.done(self.care("2026-06-01", unit="day"), "2026-06-06 16:00")
        self.assertEqual(self.local(following), "2026-06-07 08:00")
        self.assertEqual(self.env["maintenance.request"].search_count([("name", "=", "Check the filter")]), 2)

    def test_late_in_the_evening(self):
        """At 11 at night in Chicago it is tomorrow in UTC already. The next one is tomorrow, not the day after."""
        self.assertEqual(self.local(self.done(self.care("2026-06-01", unit="day"), "2026-06-02 04:00")), "2026-06-02 08:00")

    def test_done_early(self):
        self.assertEqual(self.local(self.done(self.care("2026-06-05"), "2026-06-03 15:00")), "2026-06-12 08:00")

    def test_the_last_day_of_the_month(self):
        first = self.care("2026-01-31", unit="month")
        second = self.done(first, "2026-01-31 16:00")
        self.assertEqual(self.local(second), "2026-02-28 08:00")
        third = self.done(second, "2026-02-28 16:00")
        self.assertEqual(self.local(third), "2026-03-31 08:00", "not the 28th for ever")
        self.assertEqual(self.local(self.done(self.care("2028-02-29", unit="year"), "2028-02-29 16:00")), "2029-02-28 08:00")

    def test_comes_once(self):
        """Odoo makes another one each time "Done" is written."""
        care = self.care("2026-06-01")
        following = self.done(care, "2026-06-01 15:00")
        care.with_user(self.owen).write({"state": "done"})
        care.with_user(self.owen).stage_id = self.env.ref("maintenance.stage_3")
        self.assertEqual(care.next_id, following)
        self.assertEqual(self.env["maintenance.request"].search_count([("name", "=", "Check the filter")]), 2)

    def test_dragged_on_odoos_board(self):
        care = self.care("2026-06-01")
        with freeze_time("2026-06-01 15:00"):
            care.with_user(self.owen).stage_id = self.env.ref("maintenance.stage_3")
        self.assertEqual(self.local(care.next_id), "2026-06-08 08:00")

    def test_undo(self):
        care = self.care("2026-06-01")
        following = self.done(care, "2026-06-01 15:00")
        care.with_user(self.owen).easy_open_again()
        self.assertFalse(following.exists() or care.next_id)
        self.assertTrue(self.done(care, "2026-06-01 15:00"))

    def test_undo_keeps_what_somebody_worked_on(self):
        """Done yesterday, and today somebody did something with the next one. If the old one is opened again now, that must not be lost."""
        plan = lambda following: following.with_user(self.dana).activity_schedule("mail.mail_activity_data_todo", summary="Order a filter")
        for what, touch in {
            "nothing": lambda following: None,
            "a note": lambda following: following.with_user(self.owen)._message_log(body="Bring the new filter"),
            "a file": lambda following: self.env["ir.attachment"].create({"name": "manual.txt", "raw": b"Turn left", "res_model": following._name, "res_id": following.id}),
            "an activity": plan,
            "a finished activity": lambda following: plan(following).action_done(),
            "somebody has it": lambda following: following.with_user(self.owen).easy_take(),
        }.items():
            care = self.care("2026-06-01")
            following = self.done(care, "2026-06-01 15:00")
            self.env.flush_all()
            self.env.cr.execute("UPDATE maintenance_request SET create_date = create_date - interval '1 day', write_date = write_date - interval '1 day' WHERE id = %s", [following.id])
            self.env.cr.execute("UPDATE mail_message SET create_date = create_date - interval '1 day' WHERE model = 'maintenance.request' AND res_id = %s", [following.id])
            self.env.invalidate_all()
            touch(following)
            self.env.flush_all()
            self.env.invalidate_all()
            care.with_user(self.owen).easy_open_again()
            self.assertEqual(bool(following.exists()), what != "nothing", what)
            self.assertEqual(self.done(care, "2026-06-01 15:00") == following, what != "nothing", "and there is only one next one")

    def test_the_next_one_belongs_to_nobody_either(self):
        """Nobody had it, and Owen did it. That doesn't make the filter his for ever."""
        care = self.care("2026-06-01")
        following = self.done(care, "2026-06-01 15:00")
        self.assertEqual((care.user_ids, following.user_ids.ids), (self.owen, []))

    def test_nobody_types_in_what_comes_next(self):
        """"Open again" deletes the next one. If people could say which one that is, everybody could delete what others reported."""
        theirs = self.report()
        for who in (self.theo, self.dana):
            requests, mine = self.env["maintenance.request"].with_user(who), {"name": "Mine", "user_ids": [(4, who.id)]}
            with self.assertRaises(AccessError):
                requests.create({**mine, "next_id": theirs.id})
            with self.assertRaises(AccessError):
                requests.with_context(default_next_id=theirs.id).create(mine)
            with self.assertRaises(AccessError):
                requests.create(mine).next_id = theirs

    def test_not_this_time(self):
        care = self.care("2026-06-01")
        with freeze_time("2026-06-01 15:00"):
            care.with_user(self.owen).easy_not_needed("It rains")
        self.assertEqual((care.state, self.local(care.next_id)), ("cancelled", "2026-06-08 08:00"))

    def test_cancelled_in_odoos_form_is_the_end(self):
        care = self.care("2026-06-01")
        care.cancel_equipment_request()
        self.assertFalse(care.next_id)
        gone = self.care("2026-06-01")
        gone.with_user(self.owen).stage_id = self.env.ref("maintenance.stage_4")
        self.assertFalse(gone.next_id, "the machine is scrap")

    def test_until(self):
        self.assertFalse(self.done(self.care("2026-06-01", repeat_type="until", repeat_until="2026-06-07"), "2026-06-01 15:00"))
        self.assertTrue(self.done(self.care("2026-06-01", repeat_type="until", repeat_until="2026-06-08"), "2026-06-01 15:00"))

    def test_the_next_one_is_like_the_last_one(self):
        care = self.care("2026-06-01", user_ids=[(6, 0, self.owen.ids)], schedule_end="2026-06-01 15:30:00")
        following = self.done(care, "2026-06-01 15:00")
        self.assertEqual((following.user_ids, following.maintenance_team_id, following.equipment_id, following.state), (self.owen, self.team, self.pump, "normal"))
        self.assertEqual(following.duration, 2.5)
        self.assertEqual(following.stage_id, self.env.ref("maintenance.stage_0"))

    def test_makes_no_noise(self):
        following = self.done(self.care("2026-06-01"), "2026-06-01 15:00")
        for person in (self.owen, self.dana, self.lena):
            self.assertFalse(self.heard(person, following) or self.heard(person, self.env["maintenance.request"].search([("next_id", "=", following.id)])))

    def test_in_words(self):
        self.assertEqual(self.care("2026-06-01", unit="month").rhythm, "Every month")
        self.assertEqual(self.care("2026-06-01", every=2).rhythm, "Every 2 weeks")
        self.assertFalse(self.report().rhythm)

    def test_odoos_own_way_when_switched_off(self):
        self.env["ir.config_parameter"].set_bool("easy_repairs.care", False)
        care = self.care("2026-06-01", unit="day")
        self.assertFalse(self.done(care, "2026-06-06 16:00"))
        following = self.env["maintenance.request"].search([("name", "=", "Check the filter"), ("id", "!=", care.id)])
        self.assertEqual(self.local(following), "2026-06-02 08:00", "late from the start")
