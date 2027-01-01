"""How long one lasts, learned from what people count and from what arrives.

Nothing of this is kept anywhere. It is worked out from Odoo's own stock moves each time, so whoever puts a wrong count right, puts this
right as well. The functions here know nothing about Odoo and its database: they get a list of events, and that makes them easy to check."""
from collections import namedtuple
from datetime import timedelta
from itertools import pairwise

# kind: "count" (somebody counted, the change is what was missing or too much), "came", "used" (written down when it was taken) or "gone"
# (sent back or thrown away, which says nothing about how long one lasts). "day" is the day by the clock on the wall.
Event = namedtuple("Event", "when day place change kind")
# per_day: how many go in a day. how: "counts", "deliveries", "guess", or "" when nobody knows. since: the first day that was looked at.
Pace = namedtuple("Pace", "per_day how times since")
NOBODY_KNOWS = Pace(0, "", 0, None)
# The time from one count to the next. since: the day of the first one. days: how long there was anything to use. used: what was missing.
Stretch = namedtuple("Stretch", "since days used")

DAY = timedelta(days=1)
START = 2 * DAY  # whoever counts again so soon is only putting the last count right
SHORTEST = 7  # days, before anything can be said at all
ENOUGH_DAYS, ENOUGH_USED = 56, 3  # eight weeks are plenty when at least three were used; for slow things it looks back further
QUIET = 28  # so many days without using any mean that hardly anybody uses it
OUT_OF_LINE = 3  # times as fast as usual, right next to a count with too many: that was a typo
NOTHING = 0.001  # numbers with a point are never quite zero


def stretches_between_counts(events, first_counts, left):
    """Between two counts, what is missing was used. The very first count of a place is a start: what it changes was never there or never written
    down. "left" is what the books say now, and from there it is clear when there was nothing: nobody can use what isn't there."""
    rounds = []  # one for each day on which somebody counted: (when it began, that day, and since the round before: days with something there, used)
    level, at, days, used = left - sum(event.change for event in events), None, 0, 0
    for event in events:
        if at and level > NOTHING:
            days += (event.when - at) / DAY
        level, at = level + event.change, event.when
        if event.kind == "used":
            used -= event.change
        elif event.kind == "count":
            fresh = event.when < first_counts[event.place] + START
            used -= 0 if fresh else event.change
            # Counted again so soon is putting the last one right. Together they are one round, and a typo and its correction cancel out.
            if rounds and (event.when - rounds[-1][0] < START or rounds[-1][1] == event.day or (fresh and len(rounds) == 1)):
                began, _day, days_before, used_before = rounds.pop()
                rounds.append((began, event.day, days_before + days, used_before + used))
            else:
                rounds.append((event.when, event.day, days, used))
            days = used = 0
    return [Stretch(before[1], days, used) for before, (_began, _day, days, used) in pairwise(rounds)]


def pace_from_counts(events, first_counts, left):
    """From the newest stretch backwards, because people may use more now than last spring. When there is more than there should be, somebody
    brought something and nobody wrote it down. Such a stretch says nothing about how fast it goes, so it is left out."""
    days = total = times = 0
    since = None
    for stretch in reversed(without_typos(stretches_between_counts(events, first_counts, left))):
        if days >= ENOUGH_DAYS and total >= ENOUGH_USED:
            break
        if stretch.used >= 0 and stretch.days:
            days, total, times, since = days + stretch.days, total + stretch.used, times + 1, stretch.since
    if days < SHORTEST or (not total and days < QUIET):
        return None
    return Pace(total / days, "counts", times + 1, since)


def without_typos(stretches):
    """70 typed for 7, and nobody saw it until the next count: 62 too many in one stretch, and 64 "used" in the next. Both together are right.

    More than there should be can also be something that somebody brought. Then the stretch next to it is like all the others. After a typo it
    is far out of line."""
    for number, stretch in enumerate(stretches):
        beside = [near for near in (number - 1, number + 1) if 0 <= near < len(stretches)]
        if stretch.used >= 0 or not beside:
            continue
        near = max(beside, key=lambda near: stretches[near].used)
        others = [one for place, one in enumerate(stretches) if place not in (number, near) and one.used >= 0 and one.days]
        used, days = stretch.used + stretches[near].used, stretch.days + stretches[near].days
        if others and used >= 0 and speed([stretches[near]]) > OUT_OF_LINE * speed(others):
            first, last = sorted((number, near))
            return without_typos([*stretches[:first], Stretch(stretches[first].since, days, used), *stretches[last + 1:]])
    return stretches


def speed(stretches):
    """How many went in a day."""
    days = sum(stretch.days for stretch in stretches)
    return sum(stretch.used for stretch in stretches) / days if days else 0


def pace_from_deliveries(events):
    """Without counts: what came was used up when more of it came. The last delivery is not used up yet."""
    came = {}
    for event in events:
        if event.kind == "came":
            came[event.day] = came.get(event.day, 0) + event.change
    if len(came) < 2:
        return None
    first, last = min(came), max(came)
    days = (last - first).days
    return Pace((sum(came.values()) - came[last]) / days, "deliveries", len(came), first) if days >= 2 * SHORTEST else None


def left_today(books, events, last_count, per_day, now):
    """What should be left at one place. Odoo's books only know the last count and what came since, but people went on using it."""
    since = [event for event in events if last_count and event.when > last_count]
    if not last_count:  # never counted: what came last is there, and what came before is used up
        came = [event for event in events if event.kind == "came"]
        if not came:
            return max(books, 0)
        since = [event for event in came if event.day == came[-1].day]
        level, at = max(books - sum(event.change for event in since), 0) if len({event.day for event in came}) == 1 else 0, since[0].when
    else:
        level, at = books - sum(event.change for event in since), last_count
    for event in since:
        level = max(level - per_day * ((event.when - at) / DAY), 0) + event.change
        at = event.when
    return max(level - per_day * ((now - at) / DAY), 0)
