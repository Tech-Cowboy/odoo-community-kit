from datetime import timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from odoo.exceptions import UserError
from odoo.tests import tagged

from ..clock import days_of, utc
from .common import CHICAGO, PlanCase


@tagged("post_install", "-at_install")
class TestDay(PlanCase):

    def setUp(self):
        super().setUp()
        self.event = self.make_event()
        self.event.write({"date_begin": self.at("2027-03-06 10:00"), "date_end": self.at("2027-03-06 16:00")})

    def shift(self, line, minutes, seen=None):
        return self.Plan.shift(line.id, seen or line.start.isoformat(), minutes)["moved"]

    # ---- everything later ---------------------------------------------------------------------------------------------------------------

    def test_everything_from_here_on_starts_later(self):
        self.line(self.event, "2027-03-06 08:00", "Crew")
        self.line(self.event, "2027-03-06 10:00", "Doors open", 30)
        welcome = self.line(self.event, "2027-03-06 10:30", "Welcome", 10)
        self.line(self.event, "2027-03-06 11:00", "Tour", 45)
        self.assertEqual(self.shift(welcome, 15), 2)
        self.assertEqual(self.lines(self.event), [("03-06 08:00", 0, "Crew"), ("03-06 10:00", 45, "Doors open"),
                                                  ("03-06 10:45", 10, "Welcome"), ("03-06 11:15", 45, "Tour")],
                         "What ended when this began takes longer now")
        self.assertEqual(self.event.date_begin, self.at("2027-03-06 10:00"), "The event itself is where it was")

    def test_a_second_tap_does_nothing(self):
        line = self.line(self.event, "2027-03-06 10:30", "Welcome")
        seen = line.start.isoformat()
        self.assertEqual(self.shift(line, 15, seen), 1)
        self.assertEqual(self.shift(line, 15, seen), 0, "Tapped twice, or a colleague was faster")
        self.assertEqual(self.lines(self.event)[0][0], "03-06 10:45")

    def test_a_gap_before_stays_a_gap(self):
        self.line(self.event, "2027-03-06 10:00", "Talk", 20)
        tour = self.line(self.event, "2027-03-06 11:00", "Tour")
        self.shift(tour, 30)
        self.assertEqual(self.lines(self.event), [("03-06 10:00", 20, "Talk"), ("03-06 11:30", 0, "Tour")])

    def test_lines_at_the_same_time(self):
        first = self.line(self.event, "2027-03-06 11:00", "Potting table")
        second = self.line(self.event, "2027-03-06 11:00", "Welcome")
        self.assertEqual(self.shift(second, 15), 1, "Only from the line that was tapped")
        self.assertEqual(self.shift(first, 15), 2)

    def test_the_next_day_starts_on_time(self):
        self.event.date_end = self.at("2027-03-08 14:00")
        late = self.line(self.event, "2027-03-06 20:00", "Dinner")
        self.line(self.event, "2027-03-07 00:30", "Last song")
        self.line(self.event, "2027-03-07 09:00", "Second day opens")
        self.assertEqual(self.shift(late, 60), 2, "The song after midnight belongs to the first evening")
        self.assertEqual([line[0] for line in self.lines(self.event)], ["03-06 21:00", "03-07 01:30", "03-07 09:00"])

    def test_only_the_steps_of_the_page(self):
        line = self.line(self.event, "2027-03-06 10:30", "Welcome")
        with self.assertRaises(UserError):
            self.shift(line, 7)

    # ---- days and nights ----------------------------------------------------------------------------------------------------------------

    def test_which_day_a_line_belongs_to(self):
        def days(*times):
            return [f"{day:%m-%d}" for day in days_of([(self.at("2027-" + text), minutes) for text, minutes in times], CHICAGO)]
        self.assertEqual(days(("03-06 18:00", 0), ("03-06 23:00", 0), ("03-07 01:00", 0), ("03-07 04:30", 0)), ["03-06"] * 4)
        self.assertEqual(days(("03-06 18:00", 0), ("03-07 04:30", 0)), ["03-06", "03-07"], "Ten hours later it is an early start and not a long night")
        self.assertEqual(days(("03-07 04:30", 0), ("03-07 07:00", 0)), ["03-07"] * 2, "The market starts in the dark")
        self.assertEqual(days(("03-06 21:00", 360), ("03-07 04:00", 0), ("03-07 05:00", 0)), ["03-06", "03-06", "03-07"])

    def test_times_are_typed_and_shown_in_the_time_of_the_event(self):
        self.dana.tz = "Asia/Tokyo"
        data = self.Plan.save_moment(self.event.id, False, {
            "name": "Doors  open", "day": "2027-03-06", "clock": "10:00", "minutes": "", "who": "Dana, , Owen ,Dana", "place": " Gate "})
        line = data["day"]["lines"][0]
        self.assertEqual((line["name"], line["time"], line["who"], line["place"]), ("Doors open", "10:00 AM", ["Dana", "Owen"], "Gate"))
        self.assertEqual(self.event.sudo().plan_moment_ids.start, self.at("2027-03-06 10:00"))
        self.assertEqual(data["event"]["zone"], "America/Chicago", "And the page says whose time it is")
        self.dana.tz = "America/Menominee"
        self.assertEqual(self.Plan.load(self.event.id)["event"]["zone"], "", "Another name for the same time")
        self.Plan.save_moment(self.event.id, line["id"], {"name": "Doors open", "day": "2027-03-07", "clock": "00:30", "minutes": 45, "team_only": True})
        moment = self.event.sudo().plan_moment_ids
        self.assertEqual((moment.start, moment.minutes, moment.team_only, moment.who), (self.at("2027-03-07 00:30"), 45, True, False))
        for wrong in ({"name": "", "day": "2027-03-06", "clock": "10:00"}, {"name": "x", "day": "2027-03-06", "clock": ""},
                      {"name": "x", "day": "", "clock": "10:00"},
                      {"name": "x", "day": "2027-03-06", "clock": "10:00", "minutes": "long"}):
            with self.assertRaises(UserError):
                self.Plan.save_moment(self.event.id, False, wrong)

    def test_twenty_four_hours_where_people_count_so(self):
        self.env["res.lang"].search([("code", "=", "en_US")]).time_format = "%H:%M:%S"
        self.line(self.event, "2027-03-06 16:05", "Doors close")
        self.assertEqual(self.Plan.load(self.event.id)["day"]["lines"][0]["time"], "16:05")

    def test_event_over_several_days(self):
        self.event.date_end = self.at("2027-03-08 14:00")
        for text in ("2027-03-05 15:00", "2027-03-06 10:00", "2027-03-06 20:00", "2027-03-07 01:00", "2027-03-08 09:00"):
            self.line(self.event, text, text)
        day = self.Plan.load(self.event.id)["day"]
        self.assertEqual([group["name"] for group in day["groups"]], ["Friday, March 5", "Saturday, March 6", "Monday, March 8"])
        self.assertEqual([one["day"] for one in day["days"]], ["2027-03-05", "2027-03-06", "2027-03-07", "2027-03-08", "2027-03-09"])
        shown = self.Plan._for_everybody(self.event)
        self.assertEqual(shown["day"], "Sat, Mar 6 – Mon, Mar 8")
        self.assertEqual([line["day"] for line in shown["lines"]],
                         ["Friday, March 5", "Saturday, March 6", "Saturday, March 6", "Saturday, March 6", "Monday, March 8"])

    def test_the_night_when_clocks_change(self):
        self.event.write({"date_begin": self.at("2027-03-13 20:00"), "date_end": self.at("2027-03-14 04:00")})
        dance = self.line(self.event, "2027-03-14 01:30", "Dance", 60)
        self.line(self.event, "2027-03-14 03:30", "Last bus")
        self.assertEqual(self.Plan.load(self.event.id)["day"]["lines"][0]["until"], "3:30 AM", "There is no half past two in this night")
        self.shift(dance, 60)
        self.assertEqual([line[0] for line in self.lines(self.event)], ["03-14 03:30", "03-14 04:30"])

    # ---- now and next -------------------------------------------------------------------------------------------------------------------

    def states(self, text):
        with patch("odoo.addons.event_plan.models.plan_day.now", lambda: self.at(text)):
            return [line["state"] for line in self.Plan.load(self.event.id)["day"]["lines"]]

    def test_an_hour_that_one_night_does_not_have(self):
        """On March 14, 2027 there is no 2:30. Moved to that night the line is at 3:30, and moved on it is where it was meant to be."""
        self.event.write({"date_begin": self.at("2027-03-06 18:00"), "date_end": self.at("2027-03-07 02:45")})
        song = self.line(self.event, "2027-03-07 02:30", "Last song", 15)
        self.line(self.event, "2027-03-07 01:30", "Dance", 60)
        there, back = [("03-14 01:30", 60, "Dance"), ("03-14 03:30", 15, "Last song")], [("03-07 01:30", 60, "Dance"), ("03-07 02:30", 15, "Last song")]
        self.Plan.move(self.event.id, "2027-03-13T18:00")
        self.assertEqual(self.lines(self.event), there)
        self.Plan.save_moment(self.event.id, song.id, {"name": "Last song", "day": "2027-03-14", "clock": "03:30", "minutes": 15, "who": "Cal"})
        self.Plan.move(self.event.id, "2027-03-06T18:00")
        self.assertEqual(self.lines(self.event), back, "Another name or person doesn't change what was meant")
        self.assertEqual(self.event.date_end, self.at("2027-03-07 02:45"), "The same goes for the end of the event")
        # The same on Odoo's own page.
        self.event.write({"date_begin": self.at("2027-03-13 18:00"), "date_end": self.at("2027-03-14 04:00")})
        self.assertEqual(self.lines(self.event), there)
        self.event.write({"date_begin": self.at("2027-03-06 18:00"), "date_end": self.at("2027-03-07 04:00")})
        self.assertEqual(self.lines(self.event), back)
        self.Plan.move(self.event.id, "2027-03-13T18:00")
        undo = self.Plan.shift(song.id, song.start.isoformat(), 15)["undo"]
        self.Plan.undo_shift(self.event.id, undo)
        self.Plan.move(self.event.id, "2027-03-06T18:00")
        self.assertEqual(self.lines(self.event), back, "Also after a quarter of an hour later, and that undone")
        self.Plan.move(self.event.id, "2027-03-13T18:00")
        self.Plan.save_moment(self.event.id, song.id, {"name": "Last song", "day": "2027-03-14", "clock": "04:00", "minutes": 15})
        self.Plan.move(self.event.id, "2027-03-06T18:00")
        self.assertEqual(self.lines(self.event)[1], ("03-07 04:00", 15, "Last song"), "A time that somebody typed counts from then on")

    def test_which_line_is_on(self):
        for text, minutes in (("10:00", 0), ("10:30", 90), ("11:30", 15), ("13:00", 0), ("15:00", 0)):
            self.line(self.event, f"2027-03-06 {text}", text, minutes)
        self.assertEqual(self.states("2027-03-06 09:59"), ["", "", "", "", ""])
        self.assertEqual(self.states("2027-03-06 10:10"), ["on", "", "", "", ""])
        self.assertEqual(self.states("2027-03-06 11:35"), ["over", "on", "on", "", ""], "Both are running")
        self.assertEqual(self.states("2027-03-06 11:50"), ["over", "on", "over", "", ""])
        self.assertEqual(self.states("2027-03-06 12:30"), ["over", "over", "over", "", ""], "A gap")
        self.assertEqual(self.states("2027-03-06 15:59"), ["over"] * 4 + ["on"], "The last line goes on until the end of the event")
        self.assertEqual(self.states("2027-03-06 16:00"), ["over"] * 5)

    def test_the_example_counts_from_start_and_end(self):
        self.Plan.fill_day(self.event.id, "checklist", self.house.id)
        times = {name: time for time, _minutes, name in self.lines(self.event)}
        self.assertEqual((times["Coffee for the crew, last questions"], times["Doors open"], times["Doors close"], times["Clear up and count the registers"]),
                         ("03-06 08:00", "03-06 10:00", "03-06 16:00", "03-06 16:15"))
        with self.assertRaisesRegex(UserError, "already has lines"):
            self.Plan.fill_day(self.event.id, "checklist", self.house.id)

    def test_where_the_first_lines_can_come_from(self):
        last = self.make_event(ahead=-300, name="Spring open house 2026")
        self.line(last, "2026-03-06 10:00", "Doors open")
        choices = self.Plan.day_choices(self.event.id)
        self.assertEqual([(one["name"], one["source"], one["says"].split(" · ")[1]) for one in choices["earlier"]],
                         [("Spring open house 2026", "event", "One line")])
        self.assertEqual([one["name"] for one in choices["lists"]], self.env["event.plan.checklist"].search([]).mapped("name"))

    # ---- what leaves the house ----------------------------------------------------------------------------------------------------------

    def test_only_what_is_meant_for_everybody(self):
        self.line(self.event, "2027-03-06 08:00", "Safe is under the desk", team_only=True, note="Code in the drawer")
        self.line(self.event, "2027-03-06 10:00", "Doors open", who="Lena; Theo")
        self.line(self.event, "2027-03-06 11:00", "Count the money", team_only=True)
        self.line(self.event, "2027-03-06 12:00", "Tour", 45, place="Main gate", note="Good shoes")
        self.event.note = "<p>Internal note of the event</p>"
        self.env["event.plan.partner"].create({"event_id": self.event.id, "name": "Band", "phone": "555-0118", "person": "Cal"})
        shown = self.Plan._for_everybody(self.event)
        self.assertEqual(set(shown), {"name", "cancelled", "place", "day", "zone_minutes", "now", "clock", "in_days", "everybody", "lines", "steps"})
        self.assertEqual({key for line in shown["lines"] for key in line}, {"name", "who", "place", "note", "time", "until", "from", "to", "day"})
        self.assertEqual([(line["name"], line["who"], line["to"] - line["from"]) for line in shown["lines"]],
                         [("Doors open", ["Lena", "Theo"], 7200), ("Tour", [], 2700)],
                         "The doors are open until the tour: that something else begins in between, nobody can tell from here")
        for secret in ("Safe", "drawer", "money", "555", "Cal", "Internal"):
            self.assertNotIn(secret, str(shown))

    def test_length_of_the_stay_over_midnight(self):
        self.event.write({"date_begin": self.at("2027-03-06 19:00"), "date_end": self.at("2027-03-07 01:00")})
        self.line(self.event, "2027-03-06 23:00", "Dance")
        shown = self.Plan._for_everybody(self.event)
        self.assertEqual((shown["day"], shown["lines"][0]["day"]), ("Saturday, March 6", ""), "One evening is one day")
        self.assertEqual(shown["lines"][0]["to"] - shown["lines"][0]["from"], 7200)
        self.assertRegex(self.Plan.load(self.event.id)["event"]["when"], r"^Saturday, March 6(, 2027)?, 7:00 PM – 1:00 AM$", "The year only if it is another one")

    def test_time_zone_of_the_event(self):
        berlin = ZoneInfo("Europe/Berlin")
        self.event.write({"date_tz": "Europe/Berlin", "date_begin": self.at("2027-07-10 18:00", berlin), "date_end": self.at("2027-07-10 22:00", berlin)})
        start = utc(self.at("2027-07-10 18:30", berlin).replace(tzinfo=None), ZoneInfo("UTC"))
        self.env["event.plan.moment"].create({"event_id": self.event.id, "start": start, "name": "Grill"})
        self.assertEqual(self.Plan._for_everybody(self.event)["lines"][0]["time"], "6:30 PM")
        self.assertIn(self.Plan._for_everybody(self.event)["zone_minutes"], (60, 120))

    def test_long_line_ends(self):
        self.line(self.event, "2027-03-06 17:00", "After the end")
        shown = self.Plan._for_everybody(self.event)["lines"][0]
        self.assertEqual(shown["to"] - shown["from"], timedelta(hours=1).total_seconds())
