"""Days and times the way people say them, by the clock of whoever looks at the page.

A new Odoo has its company on UTC, and most people never change that. So "today" is never the company's day here, but the one on the wall
behind the person who asks: env.tz is their time zone."""
import re
from datetime import UTC, datetime, time, timedelta

from odoo import _, fields, models
from odoo.tools import format_date, format_time


NIGHT = 12  # hours
TWO_ENDS = re.compile(r"([!?…]|\.\.\.|(?<!\.)\.)\.(?!\.)")


def one_end(words):
    """Something is called "Ready for spring?", and the sentence around it ends after that name: then one of the two signs is enough."""
    return TWO_ENDS.sub(r"\1", words)


class ManagerWords(models.AbstractModel):
    _name = "manager.words"
    _description = "Days and times in words"

    def _has(self, model, operation="read"):
        """The app is installed, and whoever looks may do that in it."""
        return model in self.env and self.env[model].has_access(operation)

    def _shift_model(self):
        """The model the shifts live in, as the week schedule names it: week.shift on its own, or whatever a bridge (such as
        week_schedule_bridge) renames it to. None when the week schedule isn't installed, so a part can tell it isn't there."""
        return self.env["week.schedule"]._shift_model() if "week.schedule" in self.env else None

    def _today(self):
        return datetime.now(self.env.tz).date()

    def _local(self, moment):
        """What the database has, as the clock on the wall shows it."""
        return moment.replace(tzinfo=UTC).astimezone(self.env.tz)

    def _day_of(self, moment):
        return self._local(moment).date() if isinstance(moment, datetime) else moment

    def _moment(self, day, clock=time()):
        """The other way around: a day and a time on the wall, for the database. Without a time it's the moment the day starts."""
        return datetime.combine(day, clock, self.env.tz).astimezone(UTC).replace(tzinfo=None)

    def _forgotten_before(self):
        """Whoever clocked in before this moment and never out has forgotten it. That is yesterday or earlier, but not for those who came late in
        the evening: they work through the night."""
        return min(self._moment(self._today()), fields.Datetime.now() - timedelta(hours=NIGHT))

    def _day(self, moment):
        """today, Tuesday, or Mon, Jan 4."""
        day = self._day_of(moment)
        ahead = (day - self._today()).days
        near = {-1: _("yesterday"), 0: _("today"), 1: _("tomorrow")}
        if ahead in near:
            return near[ahead]
        far = "EEE, MMM d" if day.year == self._today().year or 0 < ahead < 180 else "MMM d, y"
        words = format_date(self.env, day, date_format="EEEE" if -7 < ahead < 7 else far)
        return words.replace(" ", "\N{NO-BREAK SPACE}")  # never "Jan" at the end of a line

    def _first_up(self, words):
        """For the start of a row: "Mon, Jan 4" stays as it is, "tomorrow" becomes "Tomorrow"."""
        return words[:1].upper() + words[1:]

    def _time(self, moment):
        """8:05 AM, without a zero in front. Half past midnight stays 0:30 where the clock has 24 hours."""
        return re.sub(r"^0(?=\d)", "", format_time(self.env, self._local(moment).time(), time_format="short"))

    def _join(self, *words):
        """Only what there is, with commas between."""
        return ", ".join(word for word in words if word)

    def _ago(self, moment):
        days = (self._today() - self._day_of(moment)).days
        return _("today") if days <= 0 else _("yesterday") if days == 1 else _("%s days ago", days)

    def _late(self, moment):
        """How long it is over its day, for the red words in a row."""
        days = (self._today() - self._day_of(moment)).days
        return _("Due today") if days <= 0 else _("1 day late") if days == 1 else _("%s days late", days)

    def _face(self, person):
        """The picture of an employee or a user. The one of an employee comes from the list that everybody at work may see."""
        model = "hr.employee.public" if person._name == "hr.employee" else person._name
        return f"/web/image/{model}/{person.id}/avatar_128"
