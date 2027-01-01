from unittest.mock import patch

from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import BreakCase


@tagged("post_install", "-at_install")
class TestRemind(BreakCase):

    def heard(self, clock, who=None, day="2026-10-14"):
        """What the job at that time tells this person."""
        partner = (who or self.owen_user).partner_id
        before = self.env["mail.message"].search([("partner_ids", "in", partner.ids)])
        with self.clock(clock, day):
            self.env["hr.employee"]._cron_break_remind()
        return (self.env["mail.message"].search([("partner_ids", "in", partner.ids)]) - before).mapped("subject")

    def test_once_and_in_time(self):
        self.tap("08:00", "in")
        self.assertFalse(self.heard("12:29"))
        self.assertEqual(self.heard("12:30"), ["Your meal break is due by 1:00 PM"])
        self.assertFalse(self.heard("12:35"), "once is enough")
        self.tap("12:50", "meal")
        self.assertFalse(self.heard("12:55"))
        self.tap("13:20", "back")
        self.assertFalse(self.heard("17:45"))
        self.assertEqual(self.heard("17:50"), ["Your meal break is due by 6:20 PM"], "a long day has a second one")

    def test_a_short_one_is_no_meal_break(self):
        self.tap("08:00", "in")
        self.tap("10:00", "meal")
        self.tap("10:10", "back")
        self.assertEqual(self.heard("12:40"), ["Your meal break is due by 1:10 PM"])
        self.tap("12:45", "meal")
        self.tap("12:50", "back")
        self.assertFalse(self.heard("12:55"), "knows it already")

    def test_over_midnight(self):
        self.tap("21:00", "in")
        self.assertEqual(self.heard("01:31", day="2026-10-15"), ["Your meal break is due by 2:00 AM"])

    def test_by_the_clock_of_the_reader(self):
        """The company has its office in New York, and Owen works in Chicago."""
        self.company.tz = "America/New_York"
        self.tap("08:00", "in")
        self.assertEqual(self.heard("12:30"), ["Your meal break is due by 1:00 PM"])

    def test_without_a_button(self):
        """With Odoo's "Single Check-In" nobody clocks out by hand, so there is no "Start my break" to press."""
        self.assertFalse(self.owen.version_id._is_flexible())
        self.company.single_check_in = True
        self.tap("08:00", "in")
        self.assertEqual(self.owen._break_kinds(), ["rest"])
        self.assertFalse(self.heard("12:30"))
        self.assertFalse(self.heard("13:00", self.dana_user), "and no manager has to tell them")

    def test_who_does_not_hear_it(self):
        self.tap("08:00", "in", self.theo)
        self.tap("08:00", "in", self.lena)
        self.assertFalse(self.heard("15:00", self.lena_user), "hours too late helps nobody")
        self.company.break_remind = False
        self.tap("16:00", "out", self.lena)
        self.tap("16:30", "in", self.lena)
        self.assertFalse(self.heard("21:10", self.lena_user), "switched off")

    @mute_logger("odoo.addons.clock_breaks.models.employee")
    def test_one_that_fails(self):
        """The others still hear it, and the job goes on."""
        self.tap("08:00", "in")
        self.tap("08:00", "in", self.lena)
        Employee, tell = type(self.owen), type(self.owen)._break_tell

        def broken(me, *args):
            if me == self.owen:
                raise ValueError("no way to reach them")
            return tell(me, *args)

        with patch.object(Employee, "_break_tell", broken):
            self.assertTrue(self.heard("12:40", self.lena_user))
        self.assertEqual(self.heard("12:45"), ["Your meal break is due by 1:00 PM"], "and Owen hears it the next time")

    @mute_logger("odoo.addons.clock_breaks.models.employee")
    def test_one_that_keeps_failing(self):
        """Then a human has to say it. Nobody approves Owen's hours, so whoever manages all attendances hears it, once."""
        self.tap("08:00", "in")
        with patch.object(type(self.owen), "_break_tell", side_effect=ValueError("no way to reach them")):
            self.assertFalse(self.heard("12:55", self.dana_user), "there is still time to try again")
            self.assertEqual(self.heard("13:00", self.dana_user), ["Owen Pryce: the meal break is due by 1:00 PM"])
            self.assertFalse(self.heard("13:05", self.dana_user), "once is enough")

