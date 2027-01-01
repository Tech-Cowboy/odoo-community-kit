from datetime import datetime, timedelta

from odoo.tests import BaseCase, tagged

from ..models.rules import Stretch, away, due, full_minute, join, judge, shifts

HOUR, MINUTE, SECOND = timedelta(hours=1), timedelta(minutes=1), timedelta(seconds=1)
LIMIT, LEAST, GONE = 5 * HOUR, 30 * MINUTE, 4 * HOUR


def shift(*times, **more):
    """"8:00-12:00", "12:30-" ... of one day. From 24:00 on it's the next one."""
    def moment(text):
        hour, minute = text.split(":")
        return datetime(2026, 10, 14) + int(hour) * HOUR + int(minute) * MINUTE
    return [Stretch(moment(start), moment(stop) if stop else None, **more) for start, stop in (one.split("-") for one in times)]


@tagged("post_install", "-at_install")
class TestRules(BaseCase):

    def look(self, *times, now="17:00", **more):
        [now] = [one.start for one in shift(f"{now}-")]
        return judge(shift(*times, **more), now, LIMIT, LEAST)

    def test_what_went_wrong(self):
        self.assertEqual(self.look("8:00-12:00", "12:30-16:30"), "", "a good day")
        self.assertEqual(self.look("8:00-13:00"), "", "five hours are fine")
        self.assertEqual(self.look("8:00-13:01"), "missed")
        self.assertEqual(self.look("8:00-12:00", "12:20-16:30"), "short")
        self.assertEqual(self.look("8:00-10:00", "10:20-12:30"), "", "too short, but no meal break was due either")
        self.assertEqual(self.look("8:00-13:30", "14:00-17:00"), "late")
        self.assertEqual(self.look("8:00-12:00", "12:30-18:30"), "second", "there was a break, and then the second half was too long")
        self.assertEqual(self.look("8:00-13:30", "14:00-19:30"), "second", "the worst counts")

    def test_still_at_work(self):
        self.assertEqual(self.look("8:00-", now="12:59"), "")
        self.assertEqual(self.look("8:00-", now="13:05"), "missed")
        self.assertEqual(self.look("8:00-12:00", "12:30-", now="17:00"), "")

    def test_to_the_second(self):
        """The time that really passed, and no minute as a present: the pay sheet doesn't give one either."""
        before, after = shift("8:00-12:04", "12:34-16:30")
        before.stop += 50 * SECOND  # from 12:04:50 to 12:34:10
        after.start += 10 * SECOND
        self.assertEqual(away([before, after]), 29 * MINUTE + 20 * SECOND)
        self.assertEqual(judge([before, after], after.stop, LIMIT, LEAST), "short")
        self.assertEqual(full_minute(before.stop + LEAST).minute, 35, "whoever is back when the clock says 12:35 had all of it")
        after.start += 40 * SECOND
        self.assertEqual(judge([before, after], after.stop, LIMIT, LEAST), "")
        [long] = shift("8:00-13:00")
        self.assertEqual(judge([long], long.stop, LIMIT, LEAST), "")
        long.stop += SECOND
        self.assertEqual(judge([long], long.stop, LIMIT, LEAST), "missed")

    def test_breaks_typed_in_by_hand(self):
        """Odoo's own "Break Duration": nobody knows when it was, so it's believed to be in time, but it isn't good for two."""
        self.assertEqual(self.look("8:00-16:30", typed=30 * MINUTE), "")
        self.assertEqual(self.look("8:00-16:30", typed=15 * MINUTE), "short")
        self.assertEqual(self.look("8:00-19:30", typed=30 * MINUTE), "second")
        self.assertEqual(away(shift("8:00-16:30", typed=30 * MINUTE)), 30 * MINUTE, "and not twice")

    def test_midnight(self):
        night = shift("20:00-24:10", "24:40-28:30")
        self.assertEqual(shifts(night, GONE), [night], "one shift")
        self.assertEqual(judge(night, night[-1].stop, LIMIT, LEAST), "")
        self.assertEqual(away(night), 30 * MINUTE)
        self.assertEqual(len(shifts(shift("8:00-16:00", "24:00-26:00"), GONE)), 2, "went home in between")
        self.assertEqual(len(shifts(shift("8:00-12:00", "16:00-20:00"), GONE)), 2, "four hours away is no break")

    def test_odoo_cuts_a_long_day(self):
        """The plan and the overtime touch. The mark is on the first part, where the clock put it."""
        plan, overtime, later = shift("8:00-16:00", "16:00-17:00", "17:30-18:00")
        plan.to_break, overtime.cut = True, True
        [one, other] = join([overtime, later, plan])
        self.assertEqual((one.start, one.stop, one.to_break), (plan.start, overtime.stop, True))
        self.assertFalse(other.to_break)
        self.assertEqual(plan.stop, overtime.start, "what comes in stays as it is")
        # Back within a moment, by mistake: that mark is over, and going home later is going home.
        first, second = shift("8:00-12:00", "12:00-16:00")
        first.to_break = True
        self.assertFalse(join([first, second])[0].to_break)

    def test_when_it_is_due(self):
        [now] = [one.start for one in shift("12:00-")]
        self.assertEqual(due(shift("8:00-"), now, LIMIT, LEAST), now + HOUR)
        self.assertEqual(due(shift("8:00-10:00", "10:15-"), now, LIMIT, LEAST), now + 75 * MINUTE, "a short one doesn't start it again")
        self.assertEqual(due(shift("8:00-10:00", "10:30-"), now, LIMIT, LEAST), now + 210 * MINUTE)
        self.assertIsNone(due(shift("8:00-11:00"), now, LIMIT, LEAST), "gone")
        self.assertIsNone(due(shift("8:00-", told=True), now, LIMIT, LEAST), "knows it already")
