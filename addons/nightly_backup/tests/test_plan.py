from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from odoo.tests import BaseCase, tagged

from ..engine import plan

CHICAGO = "America/Chicago"


def utc(*moment):
    return datetime(*moment, tzinfo=timezone.utc)


def names(*days, hour=8):
    return [utc(*day, hour).strftime(plan.STAMP) for day in days]


@tagged("post_install", "-at_install")
class TestPlan(BaseCase):
    # ------------------------------------------------------------ the clock
    def test_two_nights_when_the_clocks_change(self):
        self.assertEqual(plan.planned(date(2027, 3, 13), 2, CHICAGO), utc(2027, 3, 13, 8), "two o'clock in winter")
        self.assertEqual(plan.planned(date(2027, 3, 14), 2, CHICAGO), utc(2027, 3, 14, 8), "two o'clock doesn't exist, so it is three")
        self.assertEqual(plan.planned(date(2027, 3, 15), 2, CHICAGO), utc(2027, 3, 15, 7), "two o'clock in summer")
        self.assertEqual(plan.planned(date(2027, 11, 7), 1, CHICAGO), utc(2027, 11, 7, 6), "one o'clock comes twice, and the first one counts")

    def test_one_backup_for_each_night_of_the_year(self):
        """Every half hour somebody looks, all year long. Each night gets one backup and each Sunday one trial, wherever the clocks change and however."""
        for zone in (CHICAGO, "America/Santiago", "Australia/Lord_Howe", "Asia/Kolkata"):  # by an hour, at midnight, by half an hour, never
            for hour in (0, 2):
                settings, now, lines, days, trials = {"hour": str(hour), "zone": zone, "sunday": "True"}, utc(2027, 1, 1), [], [], []
                while now < utc(2028, 1, 1):
                    what = plan.due(now, settings, lines)
                    if what == "now":
                        lines = [{"state": "good", "started": now, "tried": None, "trial": None}, *lines[:7]]
                        days.append(now)
                    elif what == "try":
                        lines[0].update(tried=now, trial={"records": 1})
                        trials.append(now.astimezone(ZoneInfo(zone)))
                    now += timedelta(minutes=30)
                self.assertIn(len(days), (365, 366), f"{zone} at {hour}")
                local = [day.astimezone(ZoneInfo(zone)) for day in days[1:]]
                self.assertEqual(len({day.date() for day in local}), len(local), f"{zone} at {hour}: one for each day")
                self.assertLessEqual({day.hour for day in local}, {hour, hour + 1, (hour + 1) % 24}, f"{zone} at {hour}: not at another time")
                self.assertEqual((len(trials), {day.weekday() for day in trials[1:]}), (53, {6}), f"{zone} at {hour}: the very first one, and 52 Sundays")

    # ------------------------------------------------------------ what is due
    def due(self, now, *lines, **settings):
        lines = [{"tries": 1, "tried": None, "trial": None, "finished": line["started"], **line} for line in lines]
        return plan.due(now, {"hour": "2", "zone": CHICAGO, **settings}, lines)

    def test_due(self):
        night, noon = utc(2027, 1, 13, 8), utc(2027, 1, 13, 18)
        good, failed = {"state": "good"}, {"state": "failed"}
        self.assertEqual(self.due(noon), "now", "the first one comes right after setting it up")
        self.assertIsNone(self.due(noon, {**good, "started": night}))
        self.assertIsNone(self.due(night - timedelta(minutes=1), {**good, "started": night - timedelta(days=1)}), "not a minute too early")
        self.assertEqual(self.due(night, {**good, "started": night - timedelta(days=1)}), "now")
        self.assertEqual(self.due(noon, {**good, "started": night - timedelta(days=5)}), "now", "the server was off for five days")
        self.assertEqual(self.due(noon, {"state": "waiting", "started": noon}, {**good, "started": night}), "now", "somebody has clicked")
        self.assertIsNone(self.due(night + timedelta(minutes=4), {**failed, "started": night}), "give it five minutes")
        self.assertEqual(self.due(night + timedelta(minutes=5), {**failed, "started": night}), "now")
        self.assertIsNone(self.due(night + timedelta(minutes=59), {**failed, "started": night, "tries": 7}), "after some tries only once an hour")
        self.assertEqual(self.due(night + timedelta(minutes=60), {**failed, "started": night, "tries": 7}), "now")
        self.assertIsNone(self.due(noon, {**failed, "started": noon}, {**good, "started": night}), "one by hand failed, but tonight's is there")

    def test_a_backup_from_the_future_stops_nothing(self):
        """The clock of the server was wrong for an hour, three years ahead. Without this rule there would be no backups for three years."""
        now, (older, newer, wrong) = utc(2027, 1, 13, 18), names((2027, 1, 12), (2027, 1, 13), (2030, 1, 1))
        self.assertEqual(self.due(now, {"state": "good", "started": plan.moment(wrong)}), "now")
        self.assertIsNone(self.due(now, {"state": "good", "started": now + timedelta(minutes=20)}), "a clock that was set back a little is no reason")
        self.assertEqual(plan.newest_first([wrong, older, newer], now), [newer, older, wrong], "nobody takes it for the newest in an emergency")
        self.assertEqual(plan.keep([wrong, older, newer], 1, 0, CHICAGO, now), {newer, wrong}, "tonight's isn't cleared away for it")

    def test_trial_on_sundays(self):
        sunday, good = utc(2027, 1, 10, 8), {"state": "good"}
        later = sunday + timedelta(hours=1)
        self.assertIsNone(self.due(later, {**good, "started": sunday}), "only if it is wanted")
        self.assertEqual(self.due(later, {**good, "started": sunday}, sunday="True"), "try")
        self.assertIsNone(self.due(later, {**good, "started": sunday, "tried": later}, sunday="True"), "once a week")
        monday = {**good, "started": sunday + timedelta(days=1)}
        self.assertIsNone(self.due(later + timedelta(days=1), monday, {**good, "started": sunday, "tried": later}, sunday="True"))
        self.assertEqual(self.due(later + timedelta(days=1), monday, {**good, "started": sunday}, sunday="True"), "try", "the server was off on Sunday")
        self.assertEqual(self.due(later, {**good, "started": sunday, "trial": {"asked": True}}), "try", "somebody has clicked")
        broken = {**good, "started": sunday, "tried": later, "trial": {"problem": {"what": "fewer"}}}
        self.assertIsNone(self.due(later, broken, sunday="True"), "the same one isn't tried all day")
        self.assertEqual(self.due(later + timedelta(days=1), monday, broken, sunday="True"), "try", "but the next one is, until one comes back")
        self.assertEqual(self.due(later + timedelta(days=1), monday, broken), "try", "also if it was tried by hand")

    def test_a_trial_without_room_is_none(self):
        """It is not tried all day, and a backup that really didn't come back isn't forgotten because of it."""
        sunday, good = utc(2027, 1, 10, 8), {"state": "good"}
        later, skipped = sunday + timedelta(hours=1), {"skipped": {"what": "small"}}
        tried = {**good, "started": sunday, "tried": later, "trial": skipped}
        next_day = {**good, "started": sunday + timedelta(days=1)}
        self.assertIsNone(self.due(later, tried, sunday="True"))
        self.assertIsNone(self.due(later + timedelta(days=1), next_day, tried, sunday="True"), "once a week is enough")
        broken = {**good, "started": sunday - timedelta(days=1), "tried": sunday - timedelta(days=1), "trial": {"problem": {"what": "fewer"}}}
        self.assertEqual(self.due(later + timedelta(days=1), next_day, tried, broken), "try")
        for lines, went in (([tried], {}), ([tried, broken], broken["trial"]), ([{**tried, "trial": {**skipped, "records": 4}}, broken], {**skipped, "records": 4})):
            self.assertEqual(plan.how_it_went(lines), went)

    # ------------------------------------------------------------ what is kept
    def test_keep(self):
        everything = [(utc(2027, 1, 1, 8) + timedelta(days=day)).strftime(plan.STAMP) for day in range(200)]
        now = utc(2027, 8, 1)
        kept = plan.keep(everything, 30, 12, CHICAGO, now)
        self.assertLessEqual(set(everything[-30:]), kept, "all of the last 30 days")
        self.assertEqual(sorted(kept - set(everything[-30:])), names((2027, 1, 1), (2027, 2, 1), (2027, 3, 1), (2027, 4, 1), (2027, 5, 1), (2027, 6, 1)))
        self.assertEqual(plan.keep(everything, 30, 2, CHICAGO, now) - set(everything[-30:]), {*names((2027, 6, 1))})

    def test_the_last_one_always_stays(self):
        old, now = names((2019, 5, 4), (2019, 5, 5)), utc(2027, 8, 1)
        self.assertEqual(plan.keep(old, 1, 0, CHICAGO, now), {old[1]}, "however old it is")
        self.assertEqual(plan.keep(old, 0, 0, CHICAGO, now), {old[1]}, "and whatever somebody enters")
        rare = names((2027, 1, 1), (2027, 1, 20), (2027, 3, 5))
        self.assertEqual(plan.keep(rare, 3, 0, CHICAGO, now), set(rare), "days count that have a backup, so nothing is lost while the server is off")
