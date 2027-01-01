"""Breaks in plain numbers. No database here, so that every case can be tested in two lines.

All times are counted as they really passed, to the second, and nothing is rounded in anybody's favor. The pay sheet of this kit does the same
(pay_sheets/models/hours.py), so a break that is long enough here is long enough there. Only what people read is in whole minutes.

A stretch is time at work without a gap, from clocking in to clocking out. Several of them are one shift, and what lies between them is a
break, as long as it's shorter than "gone": whoever is away for longer went home in between."""
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from itertools import pairwise

NONE = timedelta(0)
TOUCH = timedelta(seconds=5)  # Odoo cuts a long day into parts that touch, the plan and the overtime. Here they are one again
WORST = ("missed", "second", "short", "late")


@dataclass
class Stretch:
    start: datetime
    stop: datetime | None = None  # None: still at work
    typed: timedelta = NONE  # a break that somebody wrote down by hand, Odoo's "Break Duration"
    to_break: bool = False  # left for a break, not to go home
    told: bool = False  # had the reminder
    cut: bool = False  # Odoo cut this part off from the one before
    ids: list = field(default_factory=list)

    def work(self, now):
        return max((self.stop or now) - self.start - self.typed, NONE)


def join(parts):
    """Parts that touch become one stretch again."""
    whole = []
    for part in sorted(parts, key=lambda part: part.start):
        last = whole[-1] if whole else None
        if last and last.stop and part.start - last.stop <= TOUCH:
            last.stop, last.typed, last.told, last.ids = part.stop, last.typed + part.typed, last.told or part.told, last.ids + part.ids
            last.to_break = part.to_break or part.cut and last.to_break  # the mark stays on the first part when Odoo cuts
        else:
            whole.append(replace(part, ids=list(part.ids)))
    return whole


def shifts(stretches, gone):
    """The stretches of one shift together. Midnight doesn't matter: a night with a break in it is one shift."""
    found = []
    for stretch in stretches:
        last = found[-1][-1] if found else None
        if last and last.stop and stretch.start - last.stop < gone:
            found[-1].append(stretch)
        else:
            found.append([stretch])
    return found


def full_minute(moment):
    """The next full minute, for a time that people read or type without seconds: whoever is back by then had all of their break."""
    return (moment + timedelta(seconds=59)).replace(second=0, microsecond=0)


def away(shift):
    """All time off the clock within a shift."""
    return sum((other.start - one.stop for one, other in pairwise(shift)), NONE) + sum((one.typed for one in shift), NONE)


def runs(shift, now, limit, least):
    """What somebody did from one real meal break to the next: [[work, was there a break that was too short?, had the reminder?], ...]."""
    found, before = [[NONE, False, False]], None
    for stretch in shift:
        if before and stretch.start - before.stop >= least:
            found.append([NONE, False, False])
        elif before:
            found[-1][1] = True
        work = stretch.work(now)
        if stretch.typed >= least:
            # Nobody wrote down when it was. In favor of whoever wrote it: just in time.
            first = min(work, max(limit - found[-1][0], NONE))
            found[-1][0] += first
            found.append([work - first, False, stretch.told])
        else:
            work_before, short, told = found[-1]
            found[-1] = [work_before + work, short or bool(stretch.typed), told or stretch.told]
        before = stretch
    return found


def judge(shift, now, limit, least):
    """Nobody should work longer than "limit" without a meal break of at least "least". What went wrong, the worst of it:
    "missed" (no break at all), "second" (a real one, and then too long without another), "short" (only one that was too short),
    "late" (a real one, but too late), or "" if all is well."""
    found = runs(shift, now, limit, least)
    marks = {"late" if number < len(found) else "short" if short else "second" if number > 1 else "missed"
             for number, (work, short, _told) in enumerate(found, 1) if work > limit}
    return next((mark for mark in WORST if mark in marks), "")


def due(shift, now, limit, least):
    """When the next meal break has to start at the latest. None for whoever isn't at work, or knows it already."""
    work, _short, told = runs(shift, now, limit, least)[-1]
    return None if shift[-1].stop or told else now + limit - work
