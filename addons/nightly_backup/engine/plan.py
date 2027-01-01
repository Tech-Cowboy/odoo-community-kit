"""When something is due, and which backups are kept. Nothing in here looks at a clock or a database by itself, so all of it can be tried out."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

WAITS = [timedelta(minutes=minutes) for minutes in (5, 15, 60)]  # before the next try when one has failed, and an hour after each one after that
STAMP = "%Y-%m-%d_%H%M%SZ"  # the name of a backup: when it was started, in world time


def moment(name):
    return datetime.strptime(name, STAMP).replace(tzinfo=timezone.utc)


def from_the_future(started, now):
    """The clock of the server was wrong when this one was made, so nobody knows how old it really is. One hour is fine, no two clocks are the same."""
    return started > now + timedelta(hours=1)


def newest_first(names, now):
    """Those from the future come last, so that nobody takes one of them for the newest in an emergency."""
    return sorted(names, key=lambda name: (not from_the_future(moment(name), now), name), reverse=True)


def planned(day, hour, zone):
    """The moment in world time at which the backup of this day is planned.

    On the night when the clocks go forward, two o'clock doesn't exist: then it is three. When they go back, one o'clock comes twice: then it is
    the first one. Either way there is exactly one moment for each day, so no night is left out and none is done twice."""
    return datetime(day.year, day.month, day.day, hour, tzinfo=ZoneInfo(zone)).astimezone(timezone.utc)


def last_planned(now, hour, zone):
    """The latest planned moment that is over. What was started after it counts for that night."""
    today = now.astimezone(ZoneInfo(zone)).date()
    this = planned(today, hour, zone)
    return this if this <= now else planned(today - timedelta(days=1), hour, zone)


def next_planned(now, hour, zone):
    today = now.astimezone(ZoneInfo(zone)).date()
    this = planned(today, hour, zone)
    return this if this > now else planned(today + timedelta(days=1), hour, zone)


def next_try(failed, tries):
    """When it is tried again after it has failed so many times."""
    return failed + WAITS[min(tries, len(WAITS)) - 1]


def next_backup(now, settings, lines):
    """The moment of the next one: that of the next night, or a new try if this night's has failed. If the server was off at that moment, it is over
    already, and the backup is due as soon as the server is back.

    One that seems to be from the future doesn't count. Otherwise there would be no more backups until that day comes."""
    hour, zone = int(settings["hour"]), settings["zone"]
    night = last_planned(now, hour, zone)
    states = {line["state"]: line for line in reversed(lines) if night <= line["started"] and not from_the_future(line["started"], now)}
    if "good" in states:
        return next_planned(now, hour, zone)
    return next_try(states["failed"]["finished"], states["failed"]["tries"]) if "failed" in states else night


def due(now, settings, lines):
    """What there is to do for a database right now: "now" is a backup, "try" is a trial of the newest one, None is nothing."""
    hour, zone = int(settings["hour"]), settings["zone"]
    if any(line["state"] == "waiting" for line in lines) or next_backup(now, settings, lines) <= now:  # waiting: somebody has clicked on the button
        return "now"
    good = [line for line in lines if line["state"] == "good" and not from_the_future(line["started"], now)]
    if good and (good[0]["trial"] or {}).get("asked"):
        return "try"
    if good and not good[0]["tried"]:
        last = next((line for line in lines if line["tried"]), None)
        if "problem" in how_it_went(lines):
            return "try"  # the last one didn't come back. So each new one is tried until one does.
        night = last_planned(now, hour, zone).astimezone(ZoneInfo(zone)).date()
        sunday = planned(night - timedelta(days=(night.weekday() + 1) % 7), hour, zone)
        if settings.get("sunday") and good[0]["started"] >= sunday and (not last or last["tried"] < sunday):
            return "try"
    return None


def how_it_went(lines):
    """The result of the newest trial that was one. If this server has no room for it, for example, that says nothing about a backup."""
    return next((line["trial"] for line in lines if line["tried"] and {"problem", "records"} & {*(line["trial"] or {})}), {})


def keep(names, days, months, zone, now):
    """Which of these backups are kept: all from the last so many days, and the first one of each of the last so many months.

    Only days and months that have a backup are counted, and never from today's date. So nothing is lost when the server was off for a long time.
    The newest one always stays. One from the future stays as well, but doesn't count: otherwise tonight's could be cleared away for it."""
    unsure = {name for name in names if from_the_future(moment(name), now)}
    by_day, by_month = {}, {}
    for name in sorted(set(names) - unsure):
        day = moment(name).astimezone(ZoneInfo(zone)).date()
        by_day.setdefault(day, []).append(name)
        by_month.setdefault((day.year, day.month), name)
    newest_days = sorted(by_day, reverse=True)[:max(days, 1)]
    newest_months = sorted(by_month, reverse=True)[:months]
    return unsure | {name for day in newest_days for name in by_day[day]} | {by_month[month] for month in newest_months}
