from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import PlanCase


@tagged("post_install", "-at_install")
class TestRunningLate(PlanCase):
    """What is on, what comes next, "+ 15 min" and its undo, on a day on which things overlap."""

    def setUp(self):
        super().setUp()
        self.event = self.make_event()
        self.event.write({"date_begin": self.at("2027-03-06 10:00"), "date_end": self.at("2027-03-06 16:00")})
        self.doors = self.line(self.event, "2027-03-06 10:00", "Doors open", 30)
        self.table = self.line(self.event, "2027-03-06 11:00", "Potting table", 180)
        self.welcome = self.line(self.event, "2027-03-06 12:00", "Welcome", 10)
        self.speech = self.line(self.event, "2027-03-06 12:10", "Speech", 20)
        self.raffle = self.line(self.event, "2027-03-06 15:00", "Raffle")

    def when(self, text):
        return patch("odoo.addons.event_plan.models.plan_day.now", lambda: self.at("2027-03-06 " + text))

    def day(self, text):
        with self.when(text):
            return self.Plan.load(self.event.id)["day"]

    def phone(self, text):
        """What the page without a login gets to know: the names of what is on, and of what comes next."""
        with self.when(text):
            shown = self.Plan._for_everybody(self.event)
        names, first = [line["name"] for line in shown["lines"]], shown["steps"][0]
        return [names[place] for place in first["on"]], names[first["next"]] if first["next"] < len(names) else None

    # ---- now and next ---------------------------------------------------------------------------------------------------------------------

    def test_everything_that_is_running_is_on(self):
        day = self.day("12:05")
        self.assertEqual([line["state"] for line in day["lines"]], ["over", "on", "on", "", ""], "The potting table goes on while somebody says hello")
        self.assertEqual(day["next"], self.speech.id, "Never a line that has begun")
        self.assertEqual(self.phone("12:05"), (["Potting table", "Welcome"], "Speech"), "The phone is told the same")

    def test_next_is_what_starts_after_now(self):
        for text, on, following in (
                ("09:00", [], self.doors), ("10:00", ["Doors open"], self.table), ("10:45", [], self.table), ("12:10", ["Potting table", "Speech"], self.raffle),
                ("15:00", ["Raffle"], self.raffle.browse()), ("16:00", [], self.raffle.browse())):
            with self.subTest(text):
                self.assertEqual(self.day(text)["next"], following.id)
                self.assertEqual(self.phone(text), (on, following.name or None))

    def test_the_phone_knows_every_change_in_advance(self):
        """Behind the greenhouse there is no signal. What is on is right there, too, because the server said it for the whole day."""
        with self.when("12:05"):
            steps = self.Plan._for_everybody(self.event)["steps"]
        begin = self.Plan._seconds(self.at("2027-03-06 12:05"))
        self.assertEqual([((step["from"] - begin) // 60, step["on"], step["next"]) for step in steps],
                         [(0, [1, 2], 3), (5, [1, 3], 4), (25, [1], 4), (115, [], 4), (175, [4], 5), (235, [], 5)])

    def test_a_line_for_the_team_is_no_step(self):
        self.line(self.event, "2027-03-06 12:30", "Count the money", 7, team_only=True)
        with self.when("12:05"):
            shown = self.Plan._for_everybody(self.event)
        self.assertNotIn(self.Plan._seconds(self.at("2027-03-06 12:37")), [step["from"] for step in shown["steps"]], "Not even that something ends there")
        self.assertEqual(max(max(step["on"], default=0) for step in shown["steps"]), 4)

    def test_running_late_leaves_what_is_running(self):
        """The review saw it: a table that had been open for an hour was moved, and the phone called it "Next"."""
        following = self.day("12:05")["next"]
        line = self.env["event.plan.moment"].browse(following)
        self.assertEqual(self.Plan.shift(line.id, line.start.isoformat(), 15)["moved"], 2)
        self.assertEqual(self.lines(self.event), [
            ("03-06 10:00", 30, "Doors open"), ("03-06 11:00", 180, "Potting table"), ("03-06 12:00", 25, "Welcome"),
            ("03-06 12:25", 20, "Speech"), ("03-06 15:15", 0, "Raffle")])
        self.assertEqual(self.phone("12:05"), (["Potting table", "Welcome"], "Speech"))

    # ---- undo -----------------------------------------------------------------------------------------------------------------------------

    def shift(self, line, minutes):
        return self.Plan.shift(line.id, line.start.isoformat(), minutes)

    def test_undo_puts_back_exactly_what_was_there(self):
        late = self.line(self.event, "2027-03-06 23:50", "Last bus", 15)  # more than six hours after the line before
        before = self.lines(self.event)
        for line, minutes in ((self.speech, -15), (self.speech, 15), (self.welcome, -60), (self.table, 120), (late, 15), (late, 60), (self.doors, -30)):
            with self.subTest(line=line.name, minutes=minutes):
                answer = self.shift(line, minutes)
                self.assertNotEqual(self.lines(self.event), before)
                self.assertEqual(self.Plan.undo_shift(self.event.id, answer["undo"])["moved"], len(answer["undo"]))
                self.assertEqual(self.lines(self.event), before)

    def test_a_line_never_loses_its_length(self):
        """Ten minutes, and what follows starts fifteen earlier: nothing is left to take away. Without a length it would last until the next line."""
        self.shift(self.speech, -15)
        self.assertEqual((self.welcome.minutes, self.speech.start), (10, self.at("2027-03-06 11:55")))

    def test_undo_leaves_what_somebody_else_changed(self):
        undo = self.shift(self.speech, 15)["undo"]
        self.raffle.minutes = 40
        now = self.lines(self.event)
        self.assertEqual(self.Plan.undo_shift(self.event.id, undo)["moved"], 0)
        self.assertEqual(self.lines(self.event), now, "All of it or nothing")
        undo = self.shift(self.speech, 15)["undo"]
        self.raffle.unlink()
        self.assertEqual(self.Plan.undo_shift(self.event.id, undo)["moved"], 0, "One of them is gone")
        undo = self.shift(self.speech, 15)["undo"]
        self.welcome.note = "By the fountain"
        self.assertEqual(self.Plan.undo_shift(self.event.id, undo)["moved"], 2, "A new note is no reason")
        self.assertEqual(self.welcome.note, "By the fountain")
        self.assertEqual(self.Plan.undo_shift(self.event.id, undo)["moved"], 0, "A second tap does nothing")

    def test_undo_takes_only_lines_of_this_event(self):
        undo = self.shift(self.speech, 15)["undo"]
        other = self.make_event(name="Other")
        self.assertEqual(self.Plan.undo_shift(other.id, undo)["moved"], 0)
        for wrong in ([{}], [{"id": self.speech.id, "start": "soon", "minutes": 5, "start_now": "", "minutes_now": 5}], "x", [None]):
            with self.subTest(wrong), self.assertRaises(UserError):
                self.Plan.undo_shift(self.event.id, wrong)
        self.assertEqual(self.Plan.undo_shift(self.event.id, [])["moved"], 0)
