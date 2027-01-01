"""Who is where, at which time of the day."""
from datetime import timedelta

from odoo.tests import TransactionCase, tagged

from .common import HereMixin, at


@tagged("post_install", "-at_install")
class TestDay(HereMixin, TransactionCase):

    def test_an_ordinary_morning(self):
        self.work(self.owen, "07:55")
        self.work(self.dana, "05:00", "08:05")
        self.leave(self.theo)
        self.priya.resource_calendar_id = self.hours_from("Afternoon", 13, 17)
        self.assertEqual(self.states("08:12"), {"Owen": "here", "Dana": "gone", "Theo": "off", "Priya": "expected", "Lena": "late"})
        owen, lena, dana = (self.row(who, "08:12") for who in (self.owen, self.lena, self.dana))
        self.assertEqual(owen["since"], "2026-10-14 12:55:00")
        self.assertEqual((lena["start"], lena["phone"]), ("2026-10-14 13:00:00", "(312) 555-0123"))
        self.assertEqual(dana["left"], "2026-10-14 13:05:00")

    def test_late_after_a_while(self):
        self.assertEqual(self.states("07:59")["Lena"], "expected")
        self.assertEqual(self.states("08:09")["Lena"], "expected", "ten minutes are nothing")
        self.assertEqual(self.states("08:10")["Lena"], "late")
        self.company.here_late = 0
        self.assertEqual(self.states("08:00")["Lena"], "late")

    def test_not_expected_before_the_first_day(self):
        """Somebody whose first day is still to come is not expected, and is never shown as late."""
        self.assertEqual(self.states("08:30").get("Lena"), "late", "normally she would be late by now")
        self.lena.contract_date_start = "2026-11-01"  # her first day is after this Wednesday
        self.assertNotIn("Lena", self.states("08:30"), "not yet started, so not her day")

    def test_not_expected_after_the_last_day(self):
        self.lena.contract_date_end = "2026-10-14"
        self.assertEqual(self.states("08:30")["Lena"], "late", "her last day is still one")
        self.assertNotIn("Lena", self.states("08:30", day="2026-10-15"))

    def test_who_never_came(self):
        """The day is over: that is more than late, and only managers see it."""
        self.assertEqual(self.states("16:29")["Lena"], "late")
        lena = self.row(self.lena, "16:30")
        self.assertEqual((lena["state"], lena["start"], lena["phone"]), ("missed", "2026-10-14 13:00:00", "(312) 555-0123"))
        self.company.here_everybody = True
        page = self.page("16:30", self.owen_user)
        self.assertEqual([one["name"] for one in page["people"]], ["Owen Pryce"], "only what is about themselves")
        self.assertEqual(page["rest"], 0, "and not that Lena has nothing planned")
        self.assertEqual(self.states("00:10", day="2026-10-15")["Lena"], "expected", "a new day")

    def test_hours_without_a_time(self):
        """"8 hours on that day": nobody can be late for that. This is what Odoo starts with."""
        self.lena.resource_calendar_id = self.hours_from("Eight hours", 8, 0)
        self.assertEqual(self.states("15:00")["Lena"], "expected")
        self.assertNotIn("start", {key: value for key, value in self.row(self.lena, "15:00").items() if value})

    def test_gone_home(self):
        self.work(self.owen, "08:00", "11:00")
        self.assertEqual(self.states("11:05")["Owen"], "gone", "and not late for the afternoon")
        self.work(self.owen, "15:30")
        self.assertEqual(self.row(self.owen, "15:40")["since"], "2026-10-14 20:30:00", "back after hours: that is something new")

    def test_a_short_time_away(self):
        """A break with Odoo's own buttons, out and in again: here since the morning."""
        self.work(self.owen, "08:00", "12:00")
        self.work(self.owen, "12:30")
        row = self.row(self.owen, "13:00")
        self.assertEqual((row["since"], row["again"]), ("2026-10-14 13:00:00", "2026-10-14 17:30:00"), "the tablet and Odoo's own clock say the second one")
        self.assertNotIn("again", self.row(self.owen, "13:00", self.priya_user) or {}, "nobody else's business")

    def test_odoo_cuts_a_long_day(self):
        """Overtime is an entry of its own, and nobody was away in between."""
        self.work(self.owen, "08:00", "16:30")
        self.work(self.owen, "16:30")
        row = self.row(self.owen, "17:00")
        self.assertEqual((row["since"], row.get("again")), ("2026-10-14 13:00:00", None))

    def test_over_midnight(self):
        self.work(self.owen, "22:00", "06:00", day="2026-10-13", last_day="2026-10-14")
        night = self.work(self.lena, "22:00", day="2026-10-13")
        self.assertEqual(self.row(self.lena, "02:00")["since"], "2026-10-14 03:00:00")
        self.assertEqual(self.states("06:30")["Owen"], "gone")
        night.check_out = at("06:00")
        self.assertEqual(self.states("09:00")["Lena"], "gone", "after a night at work nobody is late in the morning")

    def test_a_break_in_the_evening(self):
        """Midnight doesn't change since when somebody is here."""
        self.work(self.owen, "14:00", "18:30")
        self.work(self.owen, "19:00")
        for clock, day in (("23:59", "2026-10-14"), ("00:01", "2026-10-15")):
            row = self.row(self.owen, clock, day=day)
            self.assertEqual((row["state"], row["since"], row["again"]), ("here", "2026-10-14 19:00:00", "2026-10-15 00:00:00"), clock)

    def test_a_forgotten_clock(self):
        self.work(self.owen, "17:00", day="2026-10-13")
        self.assertEqual(self.states("06:59")["Owen"], "here")
        self.assertEqual(self.states("07:01")["Owen"], "long")

    def test_off(self):
        """On a free Saturday a day off is no news, and the page never says what for."""
        self.leave(self.lena)
        self.assertEqual(self.row(self.lena, "10:00"), {"id": self.lena.id, "name": "Lena Marsh", "state": "off", "phone": "", "full": True})
        self.work(self.lena, "10:30")
        self.assertEqual(self.states("10:31")["Lena"], "here", "who comes in anyway is here")
        self.assertNotIn("Root canal", str(self.page("10:00")))
        self.assertNotIn("Doctor", str(self.page("10:00")))

    def test_off_on_a_free_day(self):
        self.leave(self.lena, day="2026-10-17")
        self.assertNotIn("Lena", self.states("10:00", day="2026-10-17"))

    def test_off_for_some_hours(self):
        """At the doctor's until eleven: expected then, and only late after that."""
        self.leave(self.lena, unit="hour", request_hour_from=8, request_hour_to=11)
        self.assertEqual((self.states("09:00")["Lena"], self.row(self.lena, "09:00")["start"]), ("expected", "2026-10-14 16:00:00"))
        self.assertEqual(self.states("11:15")["Lena"], "late")

    def test_not_approved(self):
        self.leave(self.lena).with_context(leave_skip_state_check=True).state = "confirm"
        self.assertEqual(self.states("09:00")["Lena"], "late")

    def test_a_company_on_utc(self):
        """An evening in Chicago is already the next day in UTC. The page goes by the clock of whoever is looking."""
        self.work(self.owen, "08:00", "18:30")
        page = self.page("19:30")
        self.assertEqual((page["tz"], self.states("19:30")["Owen"]), ("America/Chicago", "gone"))
        self.assertFalse(self.states("00:30", day="2026-10-15").get("Owen") == "gone", "a new day has begun")

    def test_the_nights_when_the_clocks_change(self):
        company = self.company.with_context(tz="America/Chicago")
        for date, hours in (("2026-03-08", 23), ("2026-11-01", 25), ("2026-11-02", 24)):
            start, stop = company._here_day(at("12:00", date).date())
            self.assertEqual((stop - start) / timedelta(hours=1), hours, date)

    def test_not_an_absence_written_by_odoo(self):
        """Odoo can write down missing hours itself. Nobody is here because of that."""
        self.work(self.owen, "08:00", "08:01").in_mode = "technical"
        self.assertEqual(self.states("08:30")["Owen"], "late")

    def test_breaks(self):
        if "clock.breaks" not in self.env:
            self.skipTest("Breaks isn't installed")
        self.company.write({"break_meal": True, "break_rest": True, "break_meal_minutes": 30, "break_rest_minutes": 10, "break_gone": 4})
        self.work(self.owen, "08:00", "12:00").out_break = True
        with self.clock("08:00"):
            self.lena._attendance_action_change({"mode": "kiosk"})
        with self.clock("12:05"):
            self.lena._break_press("rest", {"mode": "kiosk"})
        owen, lena = self.row(self.owen, "12:10"), self.row(self.lena, "12:10")
        self.assertEqual((owen["state"], owen["since"], owen["back"]), ("break", "2026-10-14 17:00:00", "2026-10-14 17:30:00"))
        self.assertEqual((lena["state"], lena["back"], lena["kind"]), ("break", "2026-10-14 17:15:00", "rest"))
        with self.clock("12:20"):
            self.lena._break_press("back", {"mode": "kiosk"})
        with self.clock("13:00:20"):
            self.lena._break_press("rest", {"mode": "kiosk"})
        self.assertEqual(self.row(self.lena, "13:05")["back"], "2026-10-14 18:11:00", "whoever is back when the clock says 1:11 had all ten minutes")
        self.assertEqual(self.states("15:59")["Owen"], "break")
        self.assertEqual(self.states("16:00")["Owen"], "gone", "after four hours nobody comes back")
