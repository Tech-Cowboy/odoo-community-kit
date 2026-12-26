from datetime import datetime, timedelta

from odoo.tests import BaseCase, tagged

from ..models.hours import Stretch, as_clock, join, meal_breaks, split_week

MORNING = datetime(2026, 3, 2, 8)


def at(hours):
    return MORNING + timedelta(hours=hours)


def week(*hours):
    """One workweek, from its first day on."""
    return {number: round(some * 60) for number, some in enumerate(hours)}


def totals(days, rule):
    return [sum(parts) / 60 for parts in zip(*split_week(days, rule).values())]


@tagged("post_install", "-at_install")
class TestRules(BaseCase):
    def test_over_forty_hours_a_week(self):
        self.assertEqual(totals(week(8, 8, 8, 8, 8), "week"), [40, 0, 0])
        self.assertEqual(totals(week(8, 8, 8, 13.5, 8), "week"), [40, 5.5, 0])
        self.assertEqual(split_week(week(8, 8, 8, 13.5, 8), "week")[4], [150, 330, 0], "It is the last hours of the week that are overtime")
        self.assertEqual(totals(week(8, 8, 8, 13.5, 8), "none"), [45.5, 0, 0])
        self.assertEqual(totals(week(8, 8, 8, 13.5, 8), False), [45.5, 0, 0], "Nothing chosen yet")

    def test_california(self):
        self.assertEqual(totals(week(10), "california"), [8, 2, 0])
        self.assertEqual(totals(week(13), "california"), [8, 4, 1])
        self.assertEqual(totals(week(10, 10, 10, 10), "california"), [32, 8, 0], "By the day, although it is only 40 hours a week")
        self.assertEqual(totals(week(8, 8, 8, 8, 8, 8), "california"), [40, 8, 0])
        self.assertEqual(totals(week(10, 10, 10, 10, 10, 5), "california"), [40, 15, 0], "No hour counts twice, for the day and for the week")

    def test_california_seventh_day(self):
        self.assertEqual(split_week(week(4, 4, 4, 4, 4, 4, 9), "california")[6], [0, 480, 60], "Overtime from the first minute, then double time")
        self.assertEqual(totals(week(4, 4, 4, 4, 4, 0, 9), "california"), [28, 1, 0], "With a day off in between there is no seventh day")

    def test_pieces_of_one_stretch(self):
        """Odoo cuts a long attendance into several rows that touch each other."""
        rows = [Stretch(at(8), at(15), 0, (2,)), Stretch(at(0), at(8), 30, (1,)), Stretch(at(16), at(17), 0, (3,)), Stretch(at(24), None, 0, (4,))]
        whole, later, still_there = join(rows)
        self.assertEqual((whole.length, whole.worked, whole.ids), (15 * 60, 14.5 * 60, (1, 2)))
        self.assertEqual((later.ids, still_there.ids, still_there.worked), ((3,), (4,), 0))
        self.assertEqual(len(join([Stretch(at(0), at(4)), Stretch(at(4), at(8)), Stretch(at(6), at(9))])), 2, "Overlapping is something else than touching")

    def test_meal_breaks(self):
        self.assertEqual(meal_breaks([Stretch(at(0), at(5))]), [])
        self.assertEqual(meal_breaks([Stretch(at(0), at(6))]), ["meal_agreed"])
        self.assertEqual(meal_breaks([Stretch(at(0), at(8))]), ["meal_missed"])
        self.assertEqual(meal_breaks([Stretch(at(0), at(8.5), 30)]), [], "Written down as a break. Nobody knows when")
        self.assertEqual(meal_breaks([Stretch(at(0), at(4)), Stretch(at(4.5), at(8.5))]), [])
        self.assertEqual(meal_breaks([Stretch(at(0), at(4)), Stretch(at(4.25), at(8.25))]), ["meal_missed"], "A quarter of an hour is not a meal break")
        self.assertEqual(meal_breaks([Stretch(at(0), at(5.5)), Stretch(at(6), at(8.5))]), ["meal_late"])
        self.assertEqual(meal_breaks([Stretch(at(0), at(5)), Stretch(at(5.5), at(11.5))]), ["second_agreed"])
        self.assertEqual(meal_breaks([Stretch(at(0), at(5)), Stretch(at(5.5), at(13))]), ["second_missed"])

    def test_second_meal_break(self):
        first, late = Stretch(at(0), at(5)), Stretch(at(12.5), at(13.5))  # for lunch after 5 hours, and once more after 11.5
        self.assertEqual(meal_breaks([first, Stretch(at(5.5), at(12)), late]), ["second_late"])
        self.assertEqual(meal_breaks([first, Stretch(at(5.5), at(10.5)), Stretch(at(11), at(13.5))]), [], "After exactly 10 hours of work")
        self.assertEqual(meal_breaks([first, Stretch(at(5.5), at(13.5), 30)]), [], "It can have been in time")
        self.assertEqual(meal_breaks([Stretch(at(0), at(12), 30), late]), ["second_late"], "Whenever the first one was, this one was late")
        self.assertEqual(meal_breaks([Stretch(at(0), at(10.5)), Stretch(at(11), at(14), 30)]), ["meal_late", "second_late"], "Whenever the second one was")

    def test_clock(self):
        self.assertEqual([as_clock(minutes) for minutes in (0, 5, 510, 6000)], ["0:00", "0:05", "8:30", "100:00"])
