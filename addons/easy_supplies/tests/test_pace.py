"""How long one lasts, without a database: a list of what happened goes in, a pace comes out."""
from datetime import datetime, timedelta

from odoo.tests import BaseCase, tagged

from ..models.pace import Event, left_today, pace_from_counts, pace_from_deliveries

SHED, SHOP = 1, 2
FIRST = datetime(2026, 3, 2, 15)


def on(day, kind, change, place=SHED, hour=0):
    when = FIRST + timedelta(days=day, hours=hour)
    return Event(when, when.date(), place, change, kind)


@tagged("post_install", "-at_install")
class TestPace(BaseCase):
    def learn(self, *events, start=None, left=1000):
        """left: how many the books say today. As long as it is a lot, there was always something to use."""
        return pace_from_counts(list(events), start or {SHED: FIRST, SHOP: FIRST}, left)

    def test_first_count_is_a_start(self):
        """The first count writes 8 bags into the books that nobody had written down, or takes 40 out. Neither was used."""
        self.assertIsNone(self.learn(on(0, "count", 8)))
        pace = self.learn(on(0, "count", -40), on(14, "count", -2))
        self.assertAlmostEqual(pace.per_day, 2 / 14)
        self.assertEqual((pace.how, pace.times, pace.since), ("counts", 2, FIRST.date()))

    def test_put_right_the_next_day(self):
        pace = self.learn(on(0, "count", 80), on(1, "count", -72), on(15, "count", -2))
        self.assertAlmostEqual(pace.per_day, 2 / 14)

    def test_typo_put_right_the_next_day_mid_series(self):
        """One a week, then 70 counted by mistake for 7, put right the next day. The jump and its fix are one moment, not a huge use."""
        pace = self.learn(on(0, "count", 10), on(7, "count", -1), on(14, "count", -1), on(21, "count", 62), on(22, "count", -63))
        self.assertAlmostEqual(pace.per_day, 3 / 22, delta=0.01)

    def test_typo_the_other_way(self):
        """15 there, 1 typed by mistake, 15 again the next day: not "14 used, then 14 brought", which read as one every day and a half."""
        pace = self.learn(on(0, "count", 20), on(14, "count", -2), on(28, "count", -14), on(29, "count", 14), on(42, "count", -2))
        self.assertLess(pace.per_day, 0.2, "no phantom rush of use")
        self.assertGreater(pace.per_day, 0.05, "and it is not nothing either")

    def test_typo_found_at_the_next_count(self):
        """One a week. 70 for 7, or 1 for 15, and nobody looks again until the week after."""
        for typed, right in ((62, -64), (-14, 12)):
            pace = self.learn(on(0, "count", 20), on(7, "count", -1), on(14, "count", -1), on(21, "count", typed), on(28, "count", right), on(35, "count", -1))
            self.assertAlmostEqual(pace.per_day, 5 / 35)

    def test_brought_in_a_busy_time(self):
        """Ten a week, and twenty that nobody wrote down. The weeks next to it are like the others, so this is no typo."""
        pace = self.learn(on(0, "count", 30), on(7, "count", -10), on(14, "count", 10), on(21, "count", -10), on(28, "count", -11))
        self.assertAlmostEqual(pace.per_day, 31 / 21)

    def test_counted_every_day(self):
        """Then every count is close to the one before, and it is still learned from all of them."""
        pace = self.learn(on(0, "count", 60), *(on(day, "count", -2) for day in range(1, 29)))
        self.assertAlmostEqual(pace.per_day, 2)

    def test_nothing_was_there(self):
        """One a day for ten days, then the shelf is empty for twenty. Nobody could use any, so those days say nothing."""
        pace = self.learn(on(0, "count", 10), on(10, "count", -10), on(30, "count", 0), left=0)
        self.assertAlmostEqual(pace.per_day, 1)
        later = self.learn(on(0, "count", 10), on(10, "count", -10), on(30, "came", 10), on(35, "count", -5), left=5)
        self.assertAlmostEqual(later.per_day, 1, msg="it counts from the day on which some came")

    def test_too_soon(self):
        self.assertIsNone(self.learn(on(0, "count", 8), on(4, "count", -1)), "four days say nothing")

    def test_deliveries_between_counts(self):
        """What came is in Odoo's books already, so a count only shows what is missing."""
        pace = self.learn(on(0, "count", 2), on(3, "came", 6), on(20, "count", -5))
        self.assertAlmostEqual(pace.per_day, 5 / 20)

    def test_taken_and_written_down(self):
        pace = self.learn(on(0, "count", 9), on(3, "used", -2), on(5, "gone", -3), on(20, "count", -2))
        self.assertAlmostEqual(pace.per_day, 4 / 20, msg="what was sent back or thrown away is not used")

    def test_somebody_brought_some(self):
        """More than there should be: that stretch is left out, and the others still count."""
        pace = self.learn(on(0, "count", 6), on(10, "count", -2), on(20, "count", 7), on(30, "count", -2))
        self.assertAlmostEqual(pace.per_day, 4 / 20)

    def test_the_last_weeks_count(self):
        """It went slowly in winter. Now it goes fast, and that is what matters."""
        winter = [on(0, "count", 20)] + [on(day, "count", 0) for day in range(14, 113, 14)]
        spring = [on(112 + day, "count", -4) for day in range(14, 71, 14)]
        self.assertAlmostEqual(self.learn(*winter, *spring).per_day, 4 / 14)

    def test_slow_things_look_back_further(self):
        """One roll of twine in two months: eight weeks would not be enough to say it."""
        pace = self.learn(on(0, "count", 5), on(60, "count", -1), on(120, "count", -1), on(180, "count", -1))
        self.assertAlmostEqual(pace.per_day, 1 / 60)

    def test_hardly_used(self):
        self.assertIsNone(self.learn(on(0, "count", 5), on(20, "count", 0)))
        self.assertEqual(self.learn(on(0, "count", 5), on(40, "count", 0)).per_day, 0)

    def test_two_places_on_one_walk(self):
        """Two were carried from the shed to the shop, and one was used."""
        pace = self.learn(on(0, "count", 5), on(0, "count", 1, SHOP, hour=1), on(10, "count", -3), on(10, "count", 2, SHOP, hour=1))
        self.assertAlmostEqual(pace.per_day, 1 / 10, delta=0.01)

    def test_a_place_that_is_new(self):
        pace = self.learn(on(0, "count", 5), on(10, "count", -2), on(10, "count", 9, SHOP), start={SHED: FIRST, SHOP: FIRST + timedelta(days=10)})
        self.assertAlmostEqual(pace.per_day, 2 / 10)

    def test_from_deliveries(self):
        """Four bags lasted until the next ones came."""
        pace = pace_from_deliveries([on(0, "came", 1), on(0, "came", 3), on(20, "came", 6), on(40, "came", 6)])
        self.assertAlmostEqual(pace.per_day, 10 / 40)
        self.assertEqual((pace.how, pace.times), ("deliveries", 3))
        self.assertIsNone(pace_from_deliveries([on(0, "came", 4), on(3, "came", 4)]), "two parts of one delivery")

    def test_left_today(self):
        now = FIRST + timedelta(days=10)
        self.assertAlmostEqual(left_today(6, [on(0, "count", 6)], FIRST, 0.2, now), 4)
        self.assertEqual(left_today(1, [on(0, "count", 1)], FIRST, 0.2, now), 0, "never below zero")
        # One was left and lasted five days. Then six came, three days ago: people didn't use what wasn't there.
        self.assertAlmostEqual(left_today(7, [on(0, "count", 1), on(7, "came", 6)], FIRST, 0.2, now), 6 - 0.6)
        # Never counted: what came last is there, and what came before is used up.
        self.assertAlmostEqual(left_today(12, [on(-30, "came", 6), on(0, "came", 6)], None, 0.2, now), 4)
