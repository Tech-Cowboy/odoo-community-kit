"""How the day looks, next to what waits: who is at work, who is off, and what the next seven days bring.

Like the parts, each of these looks only where its app is installed and with the rights of whoever asks. A module of your own can add something
to the week: inherit manager.day and add a method to _looks()."""
import logging
from datetime import datetime, timedelta

from odoo import _, fields, models
from odoo.fields import Domain

DAYS = 7
MANY = 4  # things on one day, or names in one line, before it says "and 3 more"
PEOPLE = 12  # faces under "At work now" before it says "and 8 more"
_logger = logging.getLogger(__name__)


class ManagerDay(models.AbstractModel):
    _name = "manager.day"
    _inherit = "manager.words"
    _description = "Today and the next days"

    def _load(self):
        return {"today": self._long(self._today()), "working": self._safe(self._working, None), "off": self._safe(self._off, None), "week": self._week()}

    def _safe(self, look, instead):
        """What breaks is left out and written into the log. The rest of the page doesn't notice."""
        try:
            with self.env.cr.savepoint():
                return look()
        except Exception:
            _logger.exception("%s of the manager page is broken", look.__name__)
            return instead

    def _long(self, day):
        return fields.Date.to_string(day)

    # ------------------------------------------------------------ today
    def _working(self):
        """Who is clocked in, also those who work through the night. Only for somebody who looks after attendances: the others see only their own."""
        if not self._has("hr.attendance") or not self.env.user.has_group("hr_attendance.group_hr_attendance_officer"):
            return None
        here = [("check_out", "=", False), ("check_in", ">=", self._forgotten_before())]
        clocks = self.env["hr.attendance"].search(here, order="check_in, id", limit=PEOPLE)
        people = [self._person(clock.employee_id, _("since %s", self._time(clock.check_in))) for clock in clocks]
        return {"count": len(people) if len(people) < PEOPLE else self.env["hr.attendance"].search_count(here), "people": people}

    def _person(self, employee, text):
        return {"id": employee.id, "name": employee.name, "face": self._face(employee), "text": text}

    def _absences(self, first, last):
        """Everybody at work may see who is off, but not why. So there is no reason on this page either."""
        return self.env["hr.leave.report.calendar"].search([
            ("state", "=", "validate"), ("request_date_from", "<=", last), ("request_date_to", ">=", first),
            ("company_id", "in", self.env.companies.ids)], order="request_date_from, id")

    def _hours(self, absence):
        """Like "2:00 hours", for whoever is away for a part of the day only."""
        return absence.duration_display if 0 < absence.duration < 1 else ""

    def _off(self):
        if not self._has("hr.leave.report.calendar"):
            return None
        off = {}
        for one in self._absences(self._today(), self._today()):
            until = _("until %s", self._day(one.request_date_to)) if one.request_date_to > self._today() else self._hours(one) or _("today")
            off.setdefault(one.employee_id, until)
        return {"count": len(off), "people": [self._person(employee, until) for employee, until in list(off.items())[:PEOPLE]]}

    # ------------------------------------------------------------ the next seven days
    def _looks(self):
        return [self._week_off, self._week_events, self._week_meetings, self._week_shifts, self._week_deliveries, self._week_tasks]

    def _week(self):
        days = [self._today() + timedelta(days=ahead) for ahead in range(DAYS)]
        found = {day: [] for day in days}
        for look in self._looks():
            for day, thing in self._safe(lambda look=look: list(look(days[0], days[-1])), []):
                if day in found:
                    found[day].append(thing)
        return [{"date": self._long(day), "name": self._first_up(self._day(day)), "things": found[day][:MANY], "more": len(found[day][MANY:])}
                for day in days]

    def _between(self, field, first, last):
        return [(field, ">=", self._moment(first)), (field, "<", self._moment(last + timedelta(days=1)))]

    def _thing(self, icon, text, record=None, late=False):
        """One line of the week. "next" is for the page when nothing waits: it says what comes next."""
        return {"icon": icon, "text": text, "at": "", "late": late, "next": True, "open": (record._name, record.id) if record else None}

    def _on_each_day(self, start, stop, first, last):
        """The days of this week that something takes, also if it began before. What ends at midnight doesn't take the day after."""
        if isinstance(stop, datetime):
            stop = max(start, stop - timedelta(seconds=1))
        start, stop = max(self._day_of(start), first), min(self._day_of(stop), last)
        return [start + timedelta(days=ahead) for ahead in range((stop - start).days + 1)]

    def _planned(self, icon, record, start, stop, first, last):
        """A fair from Friday to Sunday stands on all three days, with the time on the first. What has begun already isn't what comes next."""
        timed = isinstance(start, datetime)
        begun = start <= fields.Datetime.now() if timed else start < self._today()
        for day in self._on_each_day(start, stop, first, last):
            yield day, {**self._thing(icon, record.name, record), "next": not begun, "at": self._time(start) if timed and day == self._day_of(start) else ""}

    def _week_off(self, first, last):
        if self._has("hr.leave.report.calendar"):
            off = {}
            for one in self._absences(first, last):
                for day in self._on_each_day(one.request_date_from, one.request_date_to, first, last):
                    off.setdefault(day, {})[one.employee_id] = self._hours(one)
            for day, who in off.items():
                yield day, {**self._thing("event_available", _("%s off", self._names(who))), "next": False}

    def _names(self, who):
        """The first name is enough, unless two of them have the same."""
        first = [employee.name.split(" ")[0] for employee in who]
        return self._some([(name if first.count(name) == 1 else employee.name) + (f" ({hours})" if hours else "")
                           for name, (employee, hours) in zip(first, who.items())])

    def _some(self, names):
        return ", ".join(names[:MANY]) + (_(" and %s more", len(names) - MANY) if len(names) > MANY else "")

    def _week_events(self, first, last):
        if self._has("event.event"):
            this_week = [("date_begin", "<", self._moment(last + timedelta(days=1))), ("date_end", ">", self._moment(first))]
            for event in self.env["event.event"].search_fetch(this_week, ["name", "date_begin", "date_end"], order="date_begin, id"):
                yield from self._planned("confirmation_number", event, event.date_begin, event.date_end, first, last)

    def _week_meetings(self, first, last):
        """My own that I haven't declined, also those of the whole day. What Odoo puts there for time off is in the week already."""
        if self._has("calendar.event"):
            me = self.env.user.partner_id.id
            mine = [("partner_ids", "in", [me]), ("attendee_ids", "not any", [("partner_id", "=", me), ("state", "=", "declined")]),
                    ("res_model", "!=", "hr.leave")]
            timed = [("allday", "=", False), ("start", "<", self._moment(last + timedelta(days=1))), ("stop", ">", self._moment(first))]
            whole = [("allday", "=", True), ("start_date", "<=", last), ("stop_date", ">=", first)]
            for meeting in self.env["calendar.event"].search_fetch(
                    Domain(mine) & (Domain(timed) | Domain(whole)), ["name", "allday", "start", "stop", "start_date", "stop_date"], order="start, id"):
                start, stop = (meeting.start_date, meeting.stop_date) if meeting.allday else (meeting.start, meeting.stop)
                yield from self._planned("group", meeting, start, stop, first, last)

    def _week_shifts(self, first, last):
        shift_model = self._shift_model()
        if shift_model and self._has(shift_model, "write"):
            open_ones = {}
            for shift in self.env[shift_model].search([*self._between("start", first, last), ("open_spots", ">", 0)], order="start, id"):
                open_ones.setdefault(self._day_of(shift.start), []).append(shift.name)
            for day, names in open_ones.items():
                yield day, self._thing("person_add", _("Nobody yet: %s", self._some(list(dict.fromkeys(names)))), late=True)

    def _week_deliveries(self, first, last):
        if self.env["manager.part.deliveries"]._may():
            coming = self.env["manager.part.deliveries"]._missing(self._between("date_planned", first, last))
            for day, order in dict.fromkeys((self._day_of(line.date_planned), line.order_id) for line in coming):  # once a day, however many lines
                yield day, self._thing("local_shipping", order.partner_id.name, order)

    def _week_tasks(self, first, last):
        """Those that this person may change. A day with many tasks says how many, not all their names."""
        if self._has("project.task", "write"):
            tasks = self.env["project.task"].search_fetch(
                [*self.env["manager.tasks"]._open_tasks(), ("id", "access", "write"), *self._between("date_deadline", first, last)], ["name", "date_deadline"])
            for day, due in tasks.grouped(lambda task: self._day_of(task.date_deadline)).items():
                yield day, (self._thing("task_alt", _("%s tasks due", len(due))) if len(due) > 1 else self._thing("task_alt", _("Due: %s", due.name), due))
