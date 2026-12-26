"""From clock times to paid hours. There is no database in here, so the rules can be read and tested by themselves.

Everything is counted in whole minutes. These are the rules as we understand them, not legal advice."""
from datetime import datetime, timedelta
from typing import NamedTuple

DAY, DOUBLE, WEEK = 8 * 60, 12 * 60, 40 * 60
MEAL = 30  # a meal break is at least this long
LONG, IMPOSSIBLE = 14 * 60, 24 * 60  # in one go: worth a look, and certainly wrong
TOUCHING = timedelta(seconds=5)


class Stretch(NamedTuple):
    """Somebody at work, from coming to going."""
    start: datetime
    stop: datetime | None  # None: never clocked out
    pause: float = 0  # unpaid break, in minutes
    ids: tuple = ()  # the attendances it is made of

    @property
    def length(self):
        return (self.stop - self.start).total_seconds() / 60 if self.stop else 0

    @property
    def worked(self):
        return self.length - self.pause

    @property
    def seen(self):
        """These times and this break in words, to the minute. This is what a manager says yes to, so with any other time it is a new question."""
        return f"{self.start:%Y-%m-%d %H:%M} to {self.stop:%Y-%m-%d %H:%M}, break {round(self.pause)}" if self.stop else ""


def join(pieces):
    """Odoo's own overtime rules cut one long attendance into several that touch each other. For us it is one stretch again:
    otherwise nobody would notice that somebody was at work for 23 hours."""
    found = []
    for piece in sorted(pieces, key=lambda one: one.start):
        last = found[-1] if found else None
        if last and last.stop and piece.stop and abs(piece.start - last.stop) <= TOUCHING:
            found[-1] = Stretch(last.start, piece.stop, last.pause + piece.pause, last.ids + piece.ids)
        else:
            found.append(piece)
    return found


def split_week(days, rule):
    """{day: minutes} of one workweek becomes {day: [regular, overtime, double time]}.

    none         everything is regular
    week         over 40 hours a week is overtime (US federal law)
    california   over 8 hours a day as well, and over 12 hours a day is double time. When somebody works on all seven days of
                 the week, the seventh is overtime from the first minute, and double time after 8 hours."""
    found, regular = {}, 0
    california, all_seven = rule == "california", sum(1 for minutes in days.values() if minutes) == 7
    for number, (day, minutes) in enumerate(sorted(days.items()), 1):
        if california and all_seven and number == 7:
            found[day] = [0, min(minutes, DAY), max(minutes - DAY, 0)]
            continue
        double = max(minutes - DOUBLE, 0) if california else 0
        plain = min(minutes, DAY) if california else minutes
        if rule in ("week", "california"):
            plain = min(plain, WEEK - regular)
        regular += plain
        found[day] = [plain, minutes - double - plain, double]
    return found


def meal_breaks(stretches):
    """California: what to know about the meal breaks of one day, as a list of kinds.

    More than 5 hours of work need half an hour off, before the fifth hour is over. Up to 6 hours, both sides can agree to skip it.
    More than 10 hours need a second one, before the tenth hour is over, which can be skipped up to 12 hours. Off means clocked out, or
    written down as a break."""
    worked = sum(one.worked for one in stretches)
    if worked <= 5 * 60:
        return []
    breaks, before = [], 0  # after how many minutes of work each break began
    for one, after in zip(stretches, [*stretches[1:], None]):
        if one.pause >= MEAL:  # written down, but not when it was. So nobody is told that it was late, if it can have been in time
            breaks.append(before)
        before += one.worked
        if after and (after.start - one.stop).total_seconds() / 60 >= MEAL:
            breaks.append(before)
    if not breaks:
        return ["meal_agreed"] if worked <= 6 * 60 else ["meal_missed"]
    found = ["meal_late"] if breaks[0] > 5 * 60 else []
    if worked > 10 * 60 and len(breaks) < 2:
        found.append("second_agreed" if worked <= 12 * 60 else "second_missed")
    elif len(breaks) > 1 and breaks[1] > 10 * 60:
        found.append("second_late")
    return found


def as_clock(minutes):
    """510 becomes 8:30."""
    return f"{round(minutes) // 60}:{round(minutes) % 60:02}"
