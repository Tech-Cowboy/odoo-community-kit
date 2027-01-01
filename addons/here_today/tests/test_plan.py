"""Who should be here: from the week schedule or from Odoo's working hours, with two shifts in a day, at night, and with some hours off."""
from odoo.tests import TransactionCase, tagged

from .common import HereMixin, at


@tagged("post_install", "-at_install")
class TestPlan(HereMixin, TransactionCase):

    def parts(self, *lines):
        """Working hours with several parts: (day of the week, from, to), 0 is Monday."""
        return self.env["resource.calendar"].create({"name": "Parts", "company_id": self.company.id, "attendance_ids": [(5, 0, 0)] + [
            (0, 0, {"dayofweek": str(day), "hour_from": start, "hour_to": stop}) for day, start, stop in lines]})

    def shift(self, who, start, stop, day="2026-10-14", first_day=None):
        """On the model that the schedule really uses: with the Staff Bridge, that isn't week.shift."""
        return self.env[self.env["week.schedule"]._shift_model()].create({
            "name": "Register", "start": at(start, first_day or day), "stop": at(stop, day), "employee_ids": who.ids, "company_id": self.company.id})

    # ------------------------------------------------------------ two shifts in a day
    def test_two_shifts(self):
        """In the morning and in the evening again: still expected."""
        self.owen.resource_calendar_id = self.parts(*((day, *hours) for day in range(5) for hours in ((6, 9), (17, 20))))
        self.work(self.owen, "06:00", "09:00")
        self.assertEqual(self.states("10:00")["Owen"], "expected")
        self.assertEqual(self.states("17:15")["Owen"], "late")

    def test_two_shifts_close_together(self):
        """Three hours in between. The second one was missed, and somebody has to notice."""
        self.owen.resource_calendar_id = self.parts(*((day, *hours) for day in range(5) for hours in ((8, 12), (15, 19))))
        self.work(self.owen, "08:00", "12:00")
        owen = self.row(self.owen, "12:30")
        self.assertEqual((owen["state"], owen["left"], owen["start"]), ("expected", "2026-10-14 17:00:00", "2026-10-14 20:00:00"))
        self.assertEqual([self.states(clock)["Owen"] for clock in ("15:05", "16:30", "19:30")], ["expected", "late", "missed"])
        self.work(self.owen, "16:40", "18:50")
        self.assertEqual(self.states("18:55")["Owen"], "gone", "was here for both")

    def test_out_for_lunch(self):
        """Clocked out at noon without the break button, and planned again from one o'clock: that isn't gone home."""
        self.owen.resource_calendar_id = self.parts(*((day, *hours) for day in range(5) for hours in ((8, 12), (13, 17))))
        self.work(self.owen, "08:00", "12:00")
        owen = self.row(self.owen, "12:15")
        self.assertEqual((owen["state"], owen["left"], owen["start"]), ("expected", "2026-10-14 17:00:00", "2026-10-14 18:00:00"))
        self.company.here_everybody = True
        self.assertEqual(self.row(self.owen, "12:15", self.priya_user), {"id": self.owen.id, "name": "Owen Pryce", "state": "expected"}, "and nobody else learns when")
        self.work(self.owen, "13:02", "16:00")
        self.assertEqual(self.states("16:05")["Owen"], "gone")

    def test_away_in_the_middle_of_the_day(self):
        """At the doctor's from eleven to one, and approved."""
        self.leave(self.lena, unit="hour", request_hour_from=11, request_hour_to=13)
        self.work(self.lena, "08:00", "11:00")
        self.assertEqual((self.states("12:00")["Lena"], self.states("13:20")["Lena"]), ("expected", "late"))

    # ------------------------------------------------------------ at night
    def nights(self):
        """From ten to six, Monday to Thursday. Odoo wants these hours cut at midnight."""
        return self.parts(*((day, 22, 24) for day in range(4)), *((day, 0, 6) for day in range(1, 5)))

    def test_nights(self):
        self.owen.resource_calendar_id = self.nights()
        tuesday, wednesday, saturday = "2026-10-13", "2026-10-14", "2026-10-17"
        late = self.row(self.owen, "23:00", day=tuesday)
        self.assertEqual((late["state"], late["start"]), ("late", "2026-10-14 03:00:00"), "since ten, not since midnight")
        self.assertEqual(self.row(self.owen, "02:00", day=wednesday)["start"], "2026-10-14 03:00:00", "the same night")
        morning = self.row(self.owen, "09:00", day=wednesday)
        self.assertEqual((morning["state"], morning["start"]), ("expected", "2026-10-15 03:00:00"), "that night is over, and the next one is tonight")
        self.assertNotIn("Owen", self.states("23:00", day=saturday))
        self.work(self.owen, "22:00", "06:00", day=tuesday, last_day=wednesday)
        self.assertEqual(self.states("09:00", day=wednesday)["Owen"], "expected", "for tonight")

    def test_a_night_off(self):
        """Tuesday off is the night that begins on Tuesday, also after midnight."""
        self.owen.resource_calendar_id = self.nights()
        self.leave(self.owen, day="2026-10-13")
        self.assertEqual(self.states("05:00", day="2026-10-13")["Owen"], "late", "Monday's night isn't off")
        self.assertEqual(self.states("23:00", day="2026-10-13")["Owen"], "off")
        self.assertEqual(self.row(self.owen, "02:00", day="2026-10-14")["start"], "2026-10-15 03:00:00", "not late, and expected for the next one")
        self.assertEqual(self.states("22:30", day="2026-10-14")["Owen"], "late")

    def test_left_before_midnight(self):
        """The last night of the week. Whoever came and went home before midnight isn't late until six, unlike those who never came."""
        thursday, friday = "2026-10-15", "2026-10-16"
        for person in (self.owen, self.lena, self.theo, self.dana, self.priya):
            person.resource_calendar_id = self.nights()
        self.work(self.owen, "21:55", "23:30", day=thursday)
        self.work(self.dana, "22:00", "23:50", day=thursday)  # a break, and not back from it
        self.work(self.priya, "16:00", "21:45", day=thursday)  # the evening instead of the night
        self.work(self.lena, "08:00", "17:00", day=thursday)  # that was something else
        for clock, day in (("23:55", thursday), ("00:00", friday), ("02:01", friday), ("05:59", friday)):
            self.assertEqual(self.states(clock, day=day), {"Owen": "gone", "Dana": "gone", "Priya": "gone", "Lena": "late", "Theo": "late"}, clock)
        owen = self.row(self.owen, "02:01", day=friday)
        self.assertEqual((owen["left"], owen.get("start")), ("2026-10-16 04:30:00", None))
        self.assertEqual(self.states("06:00", day=friday), {}, "the night is over for everybody")

    def test_left_before_midnight_and_planned_again(self):
        """The next night is another one, and so are the hours after some that are off."""
        self.owen.resource_calendar_id = self.lena.resource_calendar_id = self.nights()
        self.work(self.owen, "22:00", "23:30", day="2026-10-13")
        self.work(self.lena, "22:00", "23:30", day="2026-10-13")
        self.leave(self.lena, unit="hour", request_hour_from=0, request_hour_to=3)
        owen, lena = self.row(self.owen, "02:01"), self.row(self.lena, "02:01")
        self.assertEqual((owen["state"], owen["left"], owen["start"]), ("expected", "2026-10-14 04:30:00", "2026-10-15 03:00:00"))
        self.assertEqual((lena["state"], lena["left"], lena["start"]), ("expected", "2026-10-14 04:30:00", "2026-10-14 08:00:00"))
        self.assertEqual((self.states("03:20")["Owen"], self.states("03:20")["Lena"]), ("expected", "late"))
        self.assertEqual(self.states("22:20"), {"Owen": "late", "Lena": "late", "Theo": "missed", "Priya": "missed", "Dana": "missed"})

    def test_the_evening_and_then_the_night(self):
        """Two shifts with an hour in between. Here for the first one, and missing in the second one, also after midnight."""
        self.owen.resource_calendar_id = self.parts((2, 14, 22), (2, 23, 24), (3, 0, 6))
        self.work(self.owen, "14:00", "22:05")
        for clock, day in (("23:55", "2026-10-14"), ("00:30", "2026-10-15"), ("05:00", "2026-10-15")):
            self.assertEqual(self.states(clock, day=day)["Owen"], "late", clock)

    def test_left_long_before_midnight(self):
        """From ten in the morning to two at night, and home after an hour."""
        self.owen.resource_calendar_id = self.theo.resource_calendar_id = self.parts((2, 10, 24), (3, 0, 2))
        self.work(self.owen, "10:00", "11:00")
        self.assertEqual((self.states("23:30")["Owen"], self.states("23:30")["Theo"]), ("gone", "late"))
        owen = self.row(self.owen, "00:30", day="2026-10-15")
        self.assertEqual((owen["state"], owen["left"]), ("gone", "2026-10-14 16:00:00"))
        self.assertEqual(self.states("00:30", day="2026-10-15")["Theo"], "late")
        self.assertNotIn("Owen", self.states("02:00", day="2026-10-15"))

    def test_the_last_night(self):
        self.owen.write({"resource_calendar_id": self.nights().id, "contract_date_end": "2026-10-13"})
        self.assertEqual(self.states("02:00", day="2026-10-14")["Owen"], "late", "it began on the last day")
        self.assertNotIn("Owen", self.states("22:30", day="2026-10-14"))

    # ------------------------------------------------------------ an employee whose record is on UTC, as in a new Odoo
    def test_some_hours_off_on_utc(self):
        self.lena.tz = "UTC"
        self.leave(self.lena, unit="hour", request_hour_from=8, request_hour_to=11)
        lena = self.row(self.lena, "09:00")
        self.assertEqual((lena["state"], lena["start"]), ("expected", "2026-10-14 16:00:00"))
        self.assertEqual(self.states("11:15")["Lena"], "late")

    def test_a_morning_off_on_utc(self):
        self.lena.write({"tz": "UTC", "resource_calendar_id": self.parts(*((day, *hours) for day in range(5) for hours in ((8, 12), (13, 17)))).id})
        self.leave(self.lena, unit="half_day", request_date_from_period="am", request_date_to_period="am")
        lena = self.row(self.lena, "09:00")
        self.assertEqual((lena["state"], lena["start"]), ("expected", "2026-10-14 18:00:00"))
        self.assertEqual(self.states("13:05")["Lena"], "expected")
        self.assertEqual(self.states("13:30")["Lena"], "late")

    # ------------------------------------------------------------ the week schedule
    def test_the_week_schedule(self):
        """Whoever is planned there doesn't need Odoo's working hours any more."""
        if "week.schedule" not in self.env:
            self.skipTest("Week Schedule isn't installed")
        self.assertEqual(self.states("09:00")["Lena"], "late", "no plan at all: Odoo's working hours")
        self.shift(self.lena, "10:00", "16:00")
        self.shift(self.theo, "22:00", "06:00", first_day="2026-10-13")
        self.assertEqual(self.states("09:00")["Lena"], "expected")
        self.assertEqual(self.states("10:10")["Lena"], "late")
        self.assertEqual(self.states("01:00")["Theo"], "late", "the night began yesterday")
        self.assertNotIn("Theo", self.states("09:00"), "planned this week, and not today")
        self.work(self.theo, "22:00", "23:30", day="2026-10-13")
        self.assertEqual(self.row(self.theo, "01:00")["state"], "gone", "left before midnight, and that night still goes on")
        self.assertNotIn("Theo", self.states("09:00"))
        self.leave(self.lena, day="2026-10-15")
        self.assertEqual(self.states("09:00", day="2026-10-15")["Lena"], "off", "nobody plans whoever is off")
        self.company.here_everybody = True
        lena = self.row(self.lena, "09:00", self.owen_user)
        self.assertEqual((lena["state"], lena["start"]), ("expected", "2026-10-14 15:00:00"), "the schedule is no secret")

    def test_only_one_team_is_planned(self):
        """The others still have Odoo's working hours, and those are nobody else's business."""
        if "week.schedule" not in self.env:
            self.skipTest("Week Schedule isn't installed")
        self.shift(self.theo, "10:00", "16:00")
        self.assertEqual(self.states("09:00"), {"Theo": "expected", "Owen": "late", "Priya": "late", "Dana": "late", "Lena": "late"})
        self.company.here_everybody = True
        self.assertEqual(self.row(self.lena, "07:00", self.owen_user), {"id": self.lena.id, "name": "Lena Marsh", "state": "expected"})
        self.assertIn("start", self.row(self.theo, "07:00", self.owen_user))
