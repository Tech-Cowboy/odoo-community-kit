"""The page "Breaks": everybody's work and breaks, day by day, and who didn't come back from one.

It has no data of its own. Who sees whom is Odoo's own rule for attendances: an approver sees their people, and nobody else."""
import re
from datetime import UTC, datetime, time, timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import format_time
from odoo.tools.misc import get_lang

from .rules import NONE, WORST, away, full_minute, judge, shifts

MINUTE = timedelta(minutes=1)
BACK = 14  # days in which somebody can still be brought back from a break
TOO_LONG = timedelta(hours=12)  # for a break, or for the work after it: AM for PM is always longer than that, and a night is shorter
FORGOTTEN = timedelta(minutes=30)  # a short break that took so much longer than planned: somebody forgot to end it
MARKS = (*WORST, "rest", "")  # the worst one of a day is shown


class ClockBreaks(models.AbstractModel):
    _name = "clock.breaks"
    _description = "Breaks of the Team"

    def _managers_only(self):
        if not self.env.user.has_group("hr_attendance.group_hr_attendance_officer"):
            raise AccessError(_("Only managers see the breaks of the team."))

    @api.model
    def load(self, day=None):
        """The week of that day."""
        self._managers_only()
        company, now = self.env.company, fields.Datetime.now()
        zone = company._break_zone()
        today = now.replace(tzinfo=UTC).astimezone(zone).date()
        day = fields.Date.to_date(day) or today
        first = day - timedelta(days=(day.isoweekday() - int(get_lang(self.env).week_start)) % 7)
        days = [first + timedelta(days=number) for number in range(7)]
        start = datetime.combine(first, time(), zone).astimezone(UTC).replace(tzinfo=None)
        found = self._shifts(start - timedelta(days=1), start + timedelta(days=9))
        people = {person.id: {"id": person.id, "name": person.name, "days": {}} for person in found}
        rests = self._rests(found, now)
        for person, its in found.items():
            for shift in its:
                date = shift[0].start.replace(tzinfo=UTC).astimezone(zone).date()
                if date in days:
                    self._add(people[person.id]["days"].setdefault(date.isoformat(), {
                        "work": NONE, "away": NONE, "rest": 0, "mark": "", "running": False, "entries": []}), shift, rests, now, company)
        for cell in (cell for person in people.values() for cell in person["days"].values()):
            # Rounded once and at the end, like the hours on the pay sheet. A break isn't: 29 and a half minutes are not yet 30.
            cell.update(work=round(cell["work"] / MINUTE), away=cell["away"] // MINUTE)
        shown = sorted((one for one in people.values() if one["days"]), key=lambda one: one["name"])
        return {
            "days": [date.isoformat() for date in days], "today": today.isoformat(), "tz": zone.key, "people": shown,
            "missing": self._not_back(now) if company.break_meal else [], "meal": company.break_meal, "due": company.break_due, "minutes": company.break_meal_minutes,
            "settings": self.env.user.has_group("hr_attendance.group_hr_attendance_manager"),
        }

    # ------------------------------------------------------------ what is on it
    def _shifts(self, start, stop):
        """{employee: [shift, ...]} of the chosen company, as far as the reader may see them."""
        found = self.env["hr.attendance"].with_context(allowed_company_ids=self.env.company.ids)._stretches(None, start, stop)
        people = self.env["hr.employee"].sudo().browse(found)
        return {person: shifts(found[person.id], person.company_id._break_rules()[2]) for person in people if person.company_id == self.env.company}

    def _rests(self, found, now):
        """{entry: (minutes of short breaks in it, how long the longest of them took)}. One that still runs only counts for the longest."""
        entries = [number for its in found.values() for shift in its for one in shift for number in one.ids]
        return {entry.id: (sum(rests.mapped("minutes")), max((rest.stop or now) - rest.start for rest in rests))
                for entry, rests in self.env["clock.rest"].sudo().search([("attendance_id", "in", entries)]).grouped("attendance_id").items()}

    def _add(self, cell, shift, rests, now, company):
        limit, least, _gone = company._break_rules()
        cell["work"] += sum((one.work(now) for one in shift), NONE)
        cell["away"] += away(shift)
        its = [rests[number] for one in shift for number in one.ids if number in rests]
        cell["rest"] += sum(minutes for minutes, _longest in its)
        cell["running"] = cell["running"] or not shift[-1].stop
        cell["entries"] += [number for one in shift for number in one.ids]
        forgotten = company.break_rest and any(longest >= timedelta(minutes=company.break_rest_minutes) + FORGOTTEN for _minutes, longest in its)
        cell["mark"] = min(cell["mark"], company.break_meal and judge(shift, now, limit, least) or "", "rest" if forgotten else "", key=MARKS.index)

    # ------------------------------------------------------------ who didn't come back
    def _not_back(self, now):
        """Whoever went on a break and never came back. The hours are right as they are if they went home. If they only forgot to press
        "I'm back", the hours after the break are missing."""
        missing = []
        for person, its in self._shifts(now - timedelta(days=BACK), now).items():
            gone = person.company_id._break_rules()[2]
            for shift in its:
                last = shift[-1]
                if last.stop and last.to_break and now - last.stop >= gone:
                    came = full_minute(last.stop + timedelta(minutes=person.company_id.break_meal_minutes))
                    missing.append({"entry": last.ids[-1], "name": person.name, "since": fields.Datetime.to_string(last.stop),
                                    "came": fields.Datetime.to_string(came), "left": fields.Datetime.to_string(self._usual_end(person, shift, came, now))})
        return sorted(missing, key=lambda one: one["since"], reverse=True)

    def _usual_end(self, person, shift, came, now):
        """A guess, so that there is less to type: eight hours of work, as long as that isn't still to come."""
        worked = sum((one.work(now) for one in shift), NONE)
        return min(max(came + timedelta(hours=8) - worked, came + timedelta(minutes=15)), now).replace(second=0, microsecond=0)

    def _entry(self, entry):
        """An entry by a number that comes from the browser: only one that this manager may change."""
        self._managers_only()
        hours = self.env["hr.attendance"].search([("id", "=", entry)])
        if not hours or not hours.is_manager:
            raise AccessError(_("Only a manager of this person can put that right."))
        person = hours.employee_id
        self.env.cr.execute("UPDATE hr_employee SET id = id WHERE id = %s", [person.id])  # two managers at once: one after the other, as with the button
        its = shifts(hours._stretches(person, hours.check_in - timedelta(days=1)).get(person.id, []), person.sudo().company_id._break_rules()[2])
        last = next((shift[-1] for shift in its if any(hours.id in one.ids for one in shift)), None)
        # Work after the break: another manager has said so by now, or the clock did, and this page is old. Then the mark has to stay.
        marked = hours.browse(last.ids if last and hours.id in last.ids else []).filtered("out_break")
        if not marked:
            raise UserError(_("Somebody has put that right already. Please load the page again."))
        return marked, last

    @api.model
    def went_home(self, entry):
        """They didn't come back, and that's right. The hours stay, only the mark goes."""
        marked, _stretch = self._entry(entry)
        marked.out_break = False
        marked.message_post(body=_("%s: went home from the break and didn't come back that day.", self.env.user.name))
        return self.load()

    @api.model
    def came_back(self, entry, came, left=False):
        """They did come back, and forgot to press the button. The hours after the break get an entry of their own."""
        marked, stretch = self._entry(entry)
        came, left, now = fields.Datetime.to_datetime(came), fields.Datetime.to_datetime(left or None), fields.Datetime.now()
        if came < stretch.stop.replace(second=0):
            raise UserError(_("The break started later than that."))
        if left and left <= came:
            raise UserError(_("The end has to be after the start."))
        for start, stop in ((stretch.stop, came), (came, left or now)):
            if stop - start > TOO_LONG:
                raise UserError(_("%(start)s to %(stop)s would be %(hours)s hours and %(minutes)s minutes. Please check both times, and AM and PM.",
                                  start=self._wall(start), stop=self._wall(stop), hours=(stop - start) // timedelta(hours=1), minutes=(stop - start) // MINUTE % 60))
        if max(came, left or came) > now:
            raise UserError(_("That is still to come."))
        employee = marked.employee_id
        came = max(came, stretch.stop)
        marked._break_over(stretch.stop, came)
        # The company's ordinary attendance type, never the break entry's own: on an overtime day that was already turned into overtime, so
        # copying it would count the hours after the break as overtime again. With the plain type, Odoo works the overtime out afresh.
        work = employee.sudo().company_id.attendance_work_entry_type_id or marked[:1].work_entry_type_id
        hours = self.env["hr.attendance"].create({
            "employee_id": employee.id, "check_in": came, "check_out": left, "work_entry_type_id": work.id})
        hours.message_post(body=_("%(manager)s: %(name)s forgot to press “I'm back” after the break that started at %(when)s.", manager=self.env.user.name,
                                  name=employee.sudo().name, when=self._wall(stretch.stop)))
        return self.load()

    def _wall(self, moment):
        """By the clock on the wall, without the zero in front that no clock shows."""
        return re.sub(r"^0(?=\d:)", "", format_time(self.env, moment, tz=self.env.company._break_zone().key, time_format="short"))
