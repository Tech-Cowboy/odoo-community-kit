from odoo.exceptions import ValidationError
from odoo.tests import freeze_time, tagged

from .. import keep_no_positions
from ..models.employee import NotHere
from .common import AT_HOME, AT_WORK, CHICAGO, ClockCase


@tagged("post_install", "-at_install")
class TestClock(ClockCase):

    def refused(self, spot, why, who=None):
        hours = (who or self.owen).attendance_ids
        with self.assertRaises(NotHere) as no:
            self.press(spot, who)
        self.assertEqual(no.exception.context["clock_why"], why)
        self.assertEqual((who or self.owen).attendance_ids, hours, "nothing happened")
        return no.exception

    def test_at_work(self):
        hours = self.press(AT_WORK)
        self.assertEqual((hours.in_where, hours.in_place_id, hours.in_meters), ("here", self.nursery, 20))
        self.assertEqual(hours.in_words, "Nursery, 70 feet")
        self.assertFalse(hours.out_words)
        self.assertEqual(self.press(AT_WORK), hours)
        self.assertTrue(hours.check_out)
        self.assertEqual(hours.out_words, "Nursery, 70 feet")

    def test_too_far(self):
        no = self.refused(AT_HOME, "away")
        self.assertEqual((no.context["clock_far"], no.context["clock_place"]), ("1.8 miles", "Nursery"))
        self.assertIn("about 1.8 miles from Nursery", str(no))
        self.press(AT_WORK)
        self.refused(AT_HOME, "away")
        self.assertEqual(self.owen.attendance_state, "checked_in", "clocking out from home doesn't work either")

    def test_not_sure(self):
        self.assertEqual(self.refused({**AT_WORK, "accuracy": 4000}, "rough").context["clock_sure"], "2.5 miles")

    def test_no_position(self):
        """Whatever somebody sends instead of a position: it doesn't count."""
        for spot in ({}, {"latitude": 39.8281, "longitude": -98.5792}, {**AT_WORK, "accuracy": None}, {**AT_WORK, "accuracy": "12"},
                     {**AT_WORK, "latitude": float("nan")}, {**AT_WORK, "accuracy": float("inf")}, {**AT_WORK, "accuracy": True}):
            self.refused(spot, "unknown")
        self.refused({**AT_HOME, "accuracy": -5000}, "rough")

    def test_nothing_else_is_kept(self):
        """Odoo's tracking of positions is off, and can't be switched on by accident."""
        self.assertTrue(self.company.clock_private)
        hours = self.press(AT_WORK)
        for name in ("latitude", "longitude", "location", "ip_address", "browser"):
            self.assertFalse(hours[f"in_{name}"], name)
        with self.assertRaises(ValidationError):
            self.company.attendance_device_tracking = True
        self.company.write({"clock_private": False, "attendance_device_tracking": True})
        with self.assertRaises(ValidationError):
            self.company.clock_private = True

    def test_installed_next_to_tracking(self):
        """Odoo's tracking goes off when the package is installed, also in a company that is archived at that moment."""
        closed = self.env["res.company"].create({"name": "Closed for the winter", "clock_private": False, "attendance_device_tracking": True})
        closed.active = False
        keep_no_positions(self.env)
        self.assertFalse(closed.attendance_device_tracking)

    def test_settings_page(self):
        self.company.write({"clock_private": False, "attendance_device_tracking": True})
        page = self.env["res.config.settings"].new({"company_id": self.company.id})
        page.clock_private = True
        page._onchange_clock_private()
        self.assertFalse(page.attendance_device_tracking)

    def test_both_switches_in_one_save(self):
        """The settings may switch the one off and the other one on. Only both at the same time is impossible."""
        def save(**switches):
            self.env["res.config.settings"].create({"company_id": self.company.id, **switches}).execute()
        for private in (False, True):
            save(clock_private=private, attendance_device_tracking=not private)
            self.assertEqual((self.company.clock_private, self.company.attendance_device_tracking), (private, not private))
        with self.assertRaises(ValidationError):
            save(clock_private=True, attendance_device_tracking=True)

    def test_anywhere(self):
        """The driver isn't even asked."""
        self.assertEqual(self.theo._clock_free(), "anywhere")
        self.assertEqual(self.press(who=self.theo).in_words, "May clock in anywhere")
        self.assertTrue(self.press(AT_HOME, who=self.theo).check_out)

    def test_anywhere_for_one_day(self):
        """The day is the day at work, not the one of the company, which is UTC in a new Odoo."""
        self.assertEqual(self.owen.tz or "UTC", "UTC")
        self.owen.clock_anywhere_on = "2026-03-02"
        with freeze_time("2026-03-02 05:30:00"):  # still March 1 in Chicago
            self.refused({}, "unknown")
        with freeze_time("2026-03-03 02:00:00"):  # 8 PM on March 2
            self.assertEqual(self.press().in_where, "anywhere")
        with freeze_time("2026-03-03 07:30:00"):  # 1:30 AM: the same evening, for whoever started before midnight
            self.assertEqual(self.press().out_where, "anywhere")
        with freeze_time("2026-03-03 14:00:00"):
            self.refused({}, "unknown")

    def test_clocking_out_as_a_setting(self):
        self.company.clock_out_too = False
        self.refused(AT_HOME, "away")
        self.press(AT_WORK)
        self.assertEqual(self.press().out_words, "Not asked")

    def test_switched_off(self):
        """Without a workplace, or with the switch off, Odoo's clock is as it was."""
        self.company.clock_at_work = False
        hours = self.press()
        self.assertFalse(hours.in_where or hours.in_words)
        self.press()
        self.company.clock_at_work = True
        self.nursery.active = False
        self.assertEqual(self.owen._clock_free(), "off")
        self.assertTrue(self.press())

    def test_only_the_own_company(self):
        other = self.env["res.company"].create({"name": "Somebody else"})
        self.env["clock.place"].create({"name": "At home", "point": "39.826, -98.613", "reach": 500, "tz": CHICAGO, "company_id": other.id})
        self.refused(AT_HOME, "away")
