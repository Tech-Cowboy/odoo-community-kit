from datetime import timedelta

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import BreakCase, at


@tagged("post_install", "-at_install")
class TestPage(BreakCase):

    def page(self, clock="17:00", day="2026-10-14", who=None):
        with self.clock(clock, day):
            return self.env["clock.breaks"].with_user(who or self.dana_user).with_context(allowed_company_ids=self.company.ids).load()

    def cell(self, page, name, day="2026-10-14"):
        [person] = [one for one in page["people"] if one["name"] == name]
        return person["days"][day]

    def test_the_week(self):
        for clock, want in (("08:00", "in"), ("10:00", "rest"), ("10:10", "back"), ("12:00", "meal"), ("12:30", "back"), ("16:30", "out")):
            self.tap(clock, want)
        self.tap("08:00", "in", self.lena)
        self.tap("14:00", "out", self.lena)
        page = self.page()
        self.assertEqual((page["tz"], page["today"], page["days"][0], page["days"][6]), ("America/Chicago", "2026-10-14", "2026-10-11", "2026-10-17"))
        owen, lena = self.cell(page, "Owen Pryce"), self.cell(page, "Lena Marsh")
        self.assertEqual((owen["work"], owen["away"], owen["rest"], owen["mark"]), (480, 30, 10, ""))
        self.assertEqual((lena["work"], lena["away"], lena["mark"]), (360, 0, "missed"))

    def test_a_night_is_one_day(self):
        self.tap("21:00", "in")
        self.tap("00:30", "meal", day="2026-10-15")
        self.tap("01:00", "back", day="2026-10-15")
        self.tap("05:00", "out", day="2026-10-15")
        page = self.page("09:00", "2026-10-15")
        self.assertEqual(len(page["people"][0]["days"]), 1)
        self.assertEqual((self.cell(page, "Owen Pryce")["work"], self.cell(page, "Owen Pryce")["away"]), (450, 30))

    def test_who_sees_whom(self):
        self.tap("08:00", "in")
        self.tap("08:00", "in", self.theo)
        with self.assertRaises(AccessError):
            self.page(who=self.lena_user)
        self.theo.attendance_manager_id = self.lena_user  # Lena only looks after Theo
        self.assertEqual([one["name"] for one in self.page(who=self.lena_user)["people"]], ["Theo Banks"])

    def test_went_home(self):
        self.tap("08:00", "in")
        entry = self.tap("12:00", "meal")
        self.assertFalse(self.page("15:59")["missing"], "still on the break")
        page = self.page("16:30")
        self.assertEqual([(one["name"], one["since"]) for one in page["missing"]], [("Owen Pryce", "2026-10-14 17:00:00")])
        with self.clock("17:00"):
            page = self.env["clock.breaks"].with_user(self.dana_user).with_context(allowed_company_ids=self.company.ids).went_home(entry.id)
        self.assertFalse(page["missing"])
        self.assertEqual(self.hours(), [("08:00", "12:00", False)])
        self.env.flush_all()
        self.assertIn("Dana Whitlock", " ".join(entry.message_ids.mapped("body")), "who changed what")
        self.assertIn(self.dana_user.partner_id, entry.message_ids.author_id)

    def test_came_back_and_forgot_the_button(self):
        self.tap("08:00", "in")
        entry = self.tap("12:00", "meal")
        breaks = self.env["clock.breaks"].with_user(self.dana_user).with_context(allowed_company_ids=self.company.ids)
        with self.clock("09:00", "2026-10-15"):
            [missing] = breaks.load()["missing"]
            self.assertEqual((missing["came"], missing["left"]), ("2026-10-14 17:30:00", "2026-10-14 21:30:00"), "eight hours together, as a start")
            for came, left, wrong in (("11:00", "16:00", "started later"), ("12:30", "12:10", "after the start")):
                with self.assertRaisesRegex(UserError, wrong):
                    breaks.came_back(entry.id, str(at(came)), str(at(left)))
            with self.assertRaisesRegex(UserError, "still to come"):
                breaks.came_back(entry.id, str(at("23:30")), str(at("09:30", "2026-10-15")))
            page = breaks.came_back(entry.id, str(at("12:35")), str(at("16:35")))
            self.assertFalse(page["missing"])
            self.assertEqual((self.cell(page, "Owen Pryce")["work"], self.cell(page, "Owen Pryce")["away"]), (480, 35))
            with self.assertRaisesRegex(UserError, "already"):
                breaks.came_back(entry.id, str(at("12:35")), str(at("16:35")))
        self.assertEqual(self.hours(), [("08:00", "12:00", True), ("12:35", "16:35", False)])
        self.assertIn("forgot to press", " ".join(self.owen.last_attendance_id.message_ids.mapped("body")))

    def test_times_that_cannot_be_right(self):
        """AM for PM, or a time before the break: on the page both would be the next day, and a day of twenty hours."""
        breaks = self.env["clock.breaks"].with_user(self.dana_user).with_context(allowed_company_ids=self.company.ids)
        self.tap("08:12", "in")
        entry = self.tap("12:06", "meal")
        with self.clock("20:00", "2026-10-15"):
            for came, left, wrong in ((at("12:40"), at("04:30", "2026-10-15"), "12:40.PM to 4:30.AM would be 15 hours and 50 minutes"),
                                      (at("11:50", "2026-10-15"), at("16:30", "2026-10-15"), "12:06.PM to 11:50.AM would be 23 hours and 44 minutes"),
                                      (at("12:40"), False, "12:40.PM to 8:00.PM would be 31 hours and 20 minutes")):
                with self.assertRaisesRegex(UserError, wrong):
                    breaks.came_back(entry.id, str(came), left and str(left))
            self.assertEqual(self.hours(), [("08:12", "12:06", True)])
            breaks.came_back(entry.id, str(at("12:40")), str(at("16:30")))
        self.assertEqual(self.hours(), [("08:12", "12:06", True), ("12:40", "16:30", False)])

    def test_back_in_a_night(self):
        """A break around midnight, and home in the morning of the next day."""
        breaks = self.env["clock.breaks"].with_user(self.dana_user).with_context(allowed_company_ids=self.company.ids)
        self.tap("19:00", "in")
        entry = self.tap("23:45", "meal")
        with self.clock("12:00", "2026-10-15"):
            breaks.came_back(entry.id, str(at("00:15", "2026-10-15")), str(at("06:30", "2026-10-15")))
        self.assertEqual(self.hours(), [("19:00", "23:45", True), ("00:15", "06:30", False)])

    def test_two_managers(self):
        """One has put the hours in. The other one still has the old page open, and presses a button on it."""
        breaks = self.env["clock.breaks"].with_user(self.dana_user).with_context(allowed_company_ids=self.company.ids)
        self.tap("08:00", "in")
        entry = self.tap("12:00", "meal")
        with self.clock("20:00"):
            breaks.came_back(entry.id, str(at("12:30")), str(at("16:30")))
            for press in (lambda: breaks.went_home(entry.id), lambda: breaks.came_back(entry.id, str(at("17:00")), str(at("18:00")))):
                with self.assertRaisesRegex(UserError, "put that right already"):
                    press()
        self.assertEqual(self.hours(), [("08:00", "12:00", True), ("12:30", "16:30", False)])
        self.assertNotIn("went home", " ".join(entry.message_ids.mapped("body")))

    def test_a_short_break_without_an_end(self):
        """It changes no hours, so nobody would notice. Half an hour more than planned gets a mark, while it runs and afterwards."""
        self.company.break_rest_minutes = 10
        for clock, want in (("08:00", "in"), ("09:00", "rest"), ("09:39", "back"), ("10:00", "rest")):
            self.tap(clock, want)
        self.assertEqual([self.cell(self.page(clock), "Owen Pryce")["mark"] for clock in ("10:39", "10:40")], ["", "rest"])
        self.tap("12:30", "back")
        self.tap("12:30", "meal")
        self.tap("13:00", "back")
        self.tap("16:30", "out")
        cell = self.cell(self.page(), "Owen Pryce")
        self.assertEqual((cell["work"], cell["rest"], cell["mark"]), (480, 189, "rest"))
        self.company.break_rest = False
        self.assertFalse(self.cell(self.page(), "Owen Pryce")["mark"], "not for a break that isn't used here")
        self.company.break_rest = True
        self.tap("08:00", "in", self.lena)
        self.tap("10:00", "rest", self.lena)
        self.tap("16:30", "out", self.lena)
        self.assertEqual(self.cell(self.page(), "Lena Marsh")["mark"], "missed", "what is worse comes first")

    def test_back_after_more_than_four_hours(self):
        """That was no break any more. Whoever has said so, or was brought back by a manager, isn't missing."""
        breaks = self.env["clock.breaks"].with_user(self.dana_user).with_context(allowed_company_ids=self.company.ids)
        self.tap("08:00", "in")
        entry = self.tap("12:00", "meal")
        with self.clock("20:00"):
            page = breaks.came_back(entry.id, str(at("16:30")), str(at("18:30")))
        self.assertFalse(page["missing"])
        self.assertEqual((self.cell(page, "Owen Pryce")["work"], self.cell(page, "Owen Pryce")["away"]), (360, 0))
        self.assertEqual(self.hours(), [("08:00", "12:00", False), ("16:30", "18:30", False)])
        self.tap("08:00", "in", self.lena)
        self.tap("12:00", "meal", self.lena)
        self.tap("16:15", "back", self.lena)
        self.assertFalse(self.page("20:00")["missing"], "with the button too")

    def test_came_back_on_a_day_of_overtime(self):
        """On a Saturday, Odoo counts every hour as overtime. The hours that a manager puts in count like those of the button."""
        saturday, breaks = "2026-10-17", self.env["clock.breaks"].with_user(self.dana_user).with_context(allowed_company_ids=self.company.ids)
        for who in (self.owen, self.lena):
            self.tap("08:00", "in", who, saturday)
        entry = self.tap("12:00", "meal", self.owen, saturday)
        self.tap("12:00", "meal", self.lena, saturday)
        self.tap("12:30", "back", self.lena, saturday)
        self.tap("15:30", "out", self.lena, saturday)
        with self.clock("20:00", saturday):
            breaks.came_back(entry.id, str(at("12:30", saturday)), str(at("15:30", saturday)))
        self.env.invalidate_all()
        self.assertEqual((self.worked() / timedelta(hours=1), self.owen.total_overtime), (7, self.lena.total_overtime))

    def test_seconds(self):
        """Whole minutes are only for reading: 29 minutes and 40 seconds are not 30, and what is suggested to a manager is long enough."""
        self.tap("08:00", "in")
        entry = self.tap("12:04:50", "meal")
        [missing] = self.page("17:00")["missing"]
        self.assertEqual(missing["came"], "2026-10-14 17:35:00")
        self.tap("12:34:30", "back")
        self.tap("16:00", "out")
        cell = self.cell(self.page(), "Owen Pryce")
        self.assertEqual((cell["work"], cell["away"], cell["mark"]), (450, 29, "short"))
        self.assertTrue(entry.out_break)

    def test_no_second_break(self):
        for clock, want in (("08:00", "in"), ("12:00", "meal"), ("12:30", "back"), ("18:30", "out")):
            self.tap(clock, want)
        cell = self.cell(self.page("19:00"), "Owen Pryce")
        self.assertEqual((cell["away"], cell["mark"]), (30, "second"), "half an hour of break, so it can't say that there was none")

    def test_only_a_manager_of_this_person(self):
        self.tap("08:00", "in")
        entry = self.tap("12:00", "meal")
        self.theo.attendance_manager_id = self.lena_user
        for user in (self.owen_user, self.lena_user):
            with self.clock("18:00"), self.assertRaises(AccessError):
                self.env["clock.breaks"].with_user(user).with_context(allowed_company_ids=self.company.ids).went_home(entry.id)
