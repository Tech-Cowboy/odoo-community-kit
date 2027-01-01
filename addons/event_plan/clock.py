"""Times are kept in UTC, people think in the time of the place. These helpers go back and forth, always with the time zone of the event."""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

DUE_AT = time(17)  # tasks are due at five in the afternoon where the event is: the same day also for a colleague one or two time zones away
NIGHT_ENDS = time(5)
DAYS_AFTER = 3  # so long after the end of the event the page for crew and partners still opens


def zone_of(event):
    return ZoneInfo(event.date_tz or "UTC")


def local(moment, zone):
    """UTC as Odoo keeps it -> what the clock on the wall shows there."""
    return moment.replace(tzinfo=UTC).astimezone(zone).replace(tzinfo=None)


def utc(moment, zone):
    """What the clock on the wall shows there -> UTC as Odoo keeps it."""
    return moment.replace(tzinfo=zone).astimezone(UTC).replace(tzinfo=None)


def on_the_clock(there, zone):
    """UTC for what the clock on the wall should show, and that time once more if the clock never shows it: in the night in which clocks go forward
    there is no half past two. It gets half past three then, and only who remembers what was meant finds the way back."""
    moment = utc(there, zone)
    return moment, there if local(moment, zone) != there else False


def due(day, zone):
    return utc(datetime.combine(day, DUE_AT), zone)


def now():
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


def today_in(zone):
    return local(now(), zone).date()


def moved(moment, zone, by, to=None):
    """The same time on the wall clock, some days (or hours) later, also over a weekend on which the clocks change. `to`: on the clock of another zone."""
    return utc(local(moment, zone) + by, to or zone)


def days_of(moments, zone):
    """Put the lines of an event into days. What happens after midnight still belongs to the evening before, if it follows closely.

    `moments` are (start in UTC, minutes) in order; the answer is one date for each of them.
    """
    result, last_end = [], None
    for start, minutes in moments:
        here = local(start, zone)
        goes_on = result and here.time() < NIGHT_ENDS and here.date() == result[-1] + timedelta(days=1) and start - last_end <= timedelta(hours=6)
        result.append(result[-1] if goes_on else here.date())
        last_end = start + timedelta(minutes=minutes)
    return result
