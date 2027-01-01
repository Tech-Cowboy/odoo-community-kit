"""What the page of the schedule asks the server. All of it is about one model of shifts, see _shift_model."""
import re
from collections import defaultdict
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import SQL
from odoo.tools.misc import format_date, format_time, get_lang

from .usual import AHEAD

FULL_WEEK = 40  # hours, above that a manager is asked first
SHOWN = ["name", "note", "start", "stop", "needed", "open_spots", "is_open", "can_take", "can_drop", "color"]


class WeekSchedule(models.AbstractModel):
    _name = "week.schedule"
    _description = "Week Schedule"

    @api.model
    def _shift_model(self):
        """The model with the shifts. It needs the fields of week.shift, by the same names."""
        return "week.shift"

    def _shifts(self):
        """For what the usual week does by itself."""
        return self.env[self._shift_model()].sudo().with_context(from_usual=True)

    def _ours(self):
        """Whatever is read with all rights is read for the chosen companies only."""
        return [("company_id", "in", self.env.companies.ids)]

    def _is_boss(self):
        return self.env.user.has_group("hr.group_hr_user")

    def _boss_only(self):
        if not self._is_boss():
            raise AccessError(_("Only managers plan the schedule."))

    # ------------------------------------------------------------ days and times, by the company's clock
    def _zone(self):
        """The company's clock. A new Odoo has that on UTC, and most people never change it: then the clock of whoever plans counts. The job
        at night has none, so it takes the one that the usual week was planned with."""
        zone = self.env.company.tz
        if not zone or zone == "UTC":
            zone = self.env.context.get("tz") or self.env.user.tz or self.env["week.usual"].sudo().search([
                ("tz", "!=", False), ("company_id", "=", self.env.company.id)], order="id desc", limit=1).tz
        return ZoneInfo(zone or "UTC")

    @api.model
    def clock(self):
        """The one clock of the page. The browser may stand somewhere else."""
        return self._zone().key

    def _local(self, moment):
        return moment.replace(tzinfo=UTC).astimezone(self._zone())

    def _today(self):
        return datetime.now(self._zone()).date()

    def _at(self, day, hour=0):
        return (datetime.combine(day, time(), self._zone()) + timedelta(hours=hour)).astimezone(UTC).replace(tzinfo=None)

    def _range(self, first, days=7):
        first = fields.Date.to_date(first)
        return self._at(first), self._at(first + timedelta(days=days))

    def _week_of(self, day):
        """The first day of that week, as the calendar has it."""
        return day - timedelta(days=(day.isoweekday() - int(get_lang(self.env).week_start)) % 7)

    def _clock_text(self, moment):
        return re.sub(r"^0(?=\d)", "", format_time(self.env, moment, tz=str(self._zone()), time_format="short"))

    def _hours_text(self, start, stop):
        return " – ".join(map(self._clock_text, (start, stop)))

    @api.model
    def _color(self, name):
        """The same word always has the same color."""
        return sum(map(ord, (name or "").lower())) % 11 + 1

    # ------------------------------------------------------------ who can
    def _team(self):
        return self.env["hr.employee"].sudo().search(self._ours(), order="name")

    def _person(self, number):
        """Somebody of the team, by a number that comes from the browser."""
        person = self._team().filtered(lambda one: one.id == number)
        if not person:
            raise UserError(_("This person is not on the team any more."))
        return person

    def _shift(self, number):
        """A shift by a number that comes from the browser: only one that the reader may see."""
        return self.env[self._shift_model()].search([("id", "=", number or 0)]).sudo()

    def _taken(self, people, start, stop):
        """What people have on: shifts, and time off if that app is installed. {person: [{start, stop, kind, what, id}]}"""
        found = defaultdict(list)
        for shift in self._shifts().search([("stop", ">", start), ("start", "<", stop), ("employee_ids", "in", people.ids), *self._ours()]):
            for person in shift.employee_ids & people:
                found[person.id].append({"start": shift.start, "stop": shift.stop, "kind": "shift", "what": shift.name, "id": shift.id})
        if "hr.leave" in self.env:
            for leave in self.env["hr.leave"].sudo().search([
                    ("employee_id", "in", people.ids), ("state", "in", ("confirm", "validate1", "validate")), ("date_from", "<", stop + timedelta(days=1)), ("date_to", ">", start - timedelta(days=1))]):
                first, last = leave.date_from, leave.date_to
                if leave.work_entry_type_request_unit == "day":  # a whole day off is off from midnight to midnight, not only in office hours
                    here = self.with_company(leave.employee_id.company_id)
                    first, last = here._at(leave.request_date_from), here._at(leave.request_date_to + timedelta(days=1))
                found[leave.employee_id.id].append({"start": first, "stop": last, "kind": "off" if leave.state == "validate" else "asked", "what": "", "id": leave.id})
        return found

    def _clash(self, taken, start, stop, shift=None):
        """What somebody has on at that time, besides this shift."""
        return [row for row in taken if row["start"] < stop and row["stop"] > start and (row["kind"], row["id"]) != ("shift", shift)]

    def _in_the_way(self, taken, start, stop, shift=None):
        """In words, for one person: what speaks against working at that time."""
        return list(dict.fromkeys(
            _("is off that day") if row["kind"] == "off" else _("has asked for time off") if row["kind"] == "asked"
            else _("already has %(shift)s, %(when)s", shift=row["what"], when=self._hours_text(row["start"], row["stop"]))
            for row in self._clash(taken, start, stop, shift)))

    def _planned(self, day):
        """{person: hours in the week of that day}"""
        start, stop = self._range(self._week_of(day))
        hours = defaultdict(float)
        for shift in self._shifts().search([("start", ">=", start), ("start", "<", stop), *self._ours()]):
            for person in shift.employee_ids:
                hours[person.id] += (shift.stop - shift.start).total_seconds() / 3600
        return hours

    @api.model
    def check(self, person, start, stop, shift=None):
        """What a manager should know before somebody gets a shift."""
        self._boss_only()
        who = self._person(person)
        start, stop = (fields.Datetime.to_datetime(moment) for moment in (start, stop))
        old = self._shift(shift)
        words = [f"{who.name} {text}." for text in self._in_the_way(self._taken(who, start, stop)[who.id], start, stop, old.id)]
        first, last = self._range(self._week_of(self._local(start).date()))
        counted = (old.stop - old.start).total_seconds() / 3600 if old and who in old.employee_ids and first <= old.start < last else 0
        hours = self._planned(self._local(start).date())[who.id] - counted + (stop - start).total_seconds() / 3600
        if hours > FULL_WEEK:
            words.append(_("%(who)s would have %(hours)g hours that week.", who=who.name, hours=round(hours, 1)))
        return words

    @api.model
    def people(self, start, stop, shift=None):
        """Everybody who could have a shift at that time, those who are free first."""
        self._boss_only()
        start, stop = (fields.Datetime.to_datetime(moment) for moment in (start, stop))
        team, shift = self._team(), self._shift(shift)
        if shift.employee_ids:  # nobody of another company can join them
            team = team.filtered(lambda one: one.company_id == shift.company_id)
        taken, hours, rows = self._taken(team, start, stop), self._planned(self._local(start).date()), []
        for person in team:
            why = self._in_the_way(taken[person.id], start, stop, shift.id)
            rows.append({"id": person.id, "name": person.name, "job": person.job_title or "", "hours": round(hours[person.id], 1), "on": person in shift.employee_ids, "why": ", ".join(why)})
        return sorted(rows, key=lambda row: (not row["on"], bool(row["why"]), row["name"]))

    @api.model
    def put(self, shift, people, was):
        """Who does a shift. Whoever signed up since a manager opened the list, and so is not in "was", stays on it."""
        self._boss_only()
        shift = self.env[self._shift_model()].browse(shift).exists()
        if not shift:
            raise UserError(_("This shift is not there any more."))
        shift.lock_for_update()
        shift.invalidate_recordset()
        people = self.env["hr.employee"].browse(people).exists() | shift.employee_ids.filtered(lambda one: one.id not in was)
        shift.write({"employee_ids": [(6, 0, people.ids)], "needed": max(shift.needed, len(people))})

    # ------------------------------------------------------------ the week
    @api.model
    def page(self, first, days=7):
        """The shifts of some days, for the phone and for the numbers on the buttons."""
        start, stop = self._range(first, min(days, 42))
        shifts, boss = self.env[self._shift_model()].search([("stop", ">", start), ("start", "<", stop)]), self._is_boss()
        rows = shifts.read(SHOWN)
        for shift, row in zip(shifts.sudo(), rows):
            row["people"] = [{"id": person.id, "name": person.name} for person in shift.employee_ids]
        return {"boss": boss, "today": str(self._today()), "shifts": rows, "news": self.news_count(first) if boss and days == 7 else 0}

    def _paper(self, day):
        """The week of that day as a table: a row for everybody who has a shift, and the last one for what still needs somebody."""
        first = self._week_of(day)
        start, stop = self._range(first)
        days = [first + timedelta(days=number) for number in range(7)]
        shifts = self.env[self._shift_model()].search([("start", ">=", start), ("start", "<", stop)], order="start, id").sudo()  # with the rights of the reader
        cells, hours, free = defaultdict(list), defaultdict(float), defaultdict(list)
        for shift in shifts:
            on = self._local(shift.start).date()
            cell = {"when": self._hours_text(shift.start, shift.stop), "what": shift.name, "note": shift.note or "", "count": shift.open_spots}
            for person in shift.employee_ids:
                cells[person, on].append(cell)
                hours[person] += (shift.stop - shift.start).total_seconds() / 3600
            if shift.open_spots:
                free[on].append(cell)
        return {
            "company": " · ".join(self.env.companies.mapped("name")), "title": f"{format_date(self.env, days[0], date_format='MMMM d')} – {format_date(self.env, days[-1], date_format='MMMM d, yyyy')}",
            "days": [{"name": format_date(self.env, day, date_format="EEE"), "date": format_date(self.env, day, date_format="MMM d")} for day in days],
            "people": [{"name": person.name, "hours": f"{round(hours[person], 1):g}", "days": [cells[person, day] for day in days]} for person in sorted(hours, key=lambda one: one.name.lower())],
            "free": [free[day] for day in days] if free else [],
            "now": f"{format_date(self.env, self._today(), date_format='EEE, MMM d')}, {self._clock_text(fields.Datetime.now())}", "language": (self.env.lang or "en_US").replace("_", "-"),
        }

    @api.model
    def kinds(self):
        """The usual kinds of work with their usual times, the most frequent first: one press fills in a new shift."""
        self._boss_only()
        found = defaultdict(lambda: defaultdict(int))
        for shift in self._shifts().search([("start", ">", fields.Datetime.now() - timedelta(days=60)), *self._ours()], order="start desc", limit=600):
            found[shift.name][tuple(self._local(moment).strftime("%H:%M") for moment in (shift.start, shift.stop))] += 1
        rows = [{"name": name, "from": max(times, key=times.get)[0], "to": max(times, key=times.get)[1], "color": self._color(name), "count": sum(times.values())} for name, times in found.items()]
        return sorted(rows, key=lambda row: (-row["count"], row["name"]))[:8]

    @api.model
    def add(self, vals):
        """A new shift, on one day or on several, for somebody or for nobody yet. One that ends before it starts goes on until the next day.
        "weekly" puts it into that person's usual week, and the answer is then the first day, if that is not on the schedule yet."""
        self._boss_only()
        days, person = sorted(fields.Date.to_date(day) for day in vals["days"]), vals.get("person") and self._person(vals["person"])
        start, stop = vals["hour_from"], vals["hour_to"]
        if start == stop or not (0 <= start < 24 and 0 <= stop <= 24):
            raise UserError(_("A shift has to end after it starts."))
        same = {"name": vals["name"].strip(), "note": vals.get("note") or False}
        if vals.get("weekly") and person:
            there = self.with_company(person.company_id)
            if stop < start:
                raise UserError(_("In the usual week, a shift has to end on the day it starts."))
            if there._zone() != self._zone():
                raise UserError(_("%(who)s works by another clock: %(zone)s. Put this in under Usual week, where the hours go by that one.", who=person.name, zone=there._zone().key))
            self.env["week.usual"].create([{**same, "employee_id": person.id, "weekday": str(day.weekday()), "hour_from": start, "hour_to": stop, "since": day} for day in days])
            return {"first": str(days[0]) if days[0] >= self._today() + timedelta(days=AHEAD) else False}
        return self.env[self._shift_model()].create([{
            **same, "start": self._at(day, start), "stop": self._at(day, stop + 24 * (stop < start)), "needed": max(vals.get("needed") or 1, 1),
            "is_open": bool(vals.get("is_open")), "employee_ids": [(6, 0, person.ids if person else [])]} for day in days]).ids

    @api.model
    def copy_week(self, first):
        """The week before, once more. Not what is there already or was copied before and moved since, and not what the usual week brings by
        itself. Whoever is off or busy is left out, so that the shift shows up as one that needs somebody."""
        self._boss_only()
        shifts, first = self.env[self._shift_model()], fields.Date.to_date(first)  # with the rights of the reader: only the chosen companies
        before, (start, stop), now = self._at(first - timedelta(days=7)), self._range(first), fields.Datetime.now()
        old = shifts.search([("start", ">=", before), ("start", "<", start), *self._to_copy()]).sudo()
        if old:  # of two people who press at the same moment, one waits here and is then asked again, with the copies of the other one in sight
            self.env.cr.execute(SQL("UPDATE %s SET write_date = write_date WHERE id IN %s", SQL.identifier(shifts._table), old._ids), log_exceptions=False)
        done = shifts.sudo().search([("copied_from", "in", old.ids)])
        there = list(shifts.search([("start", ">=", start), ("start", "<", stop), ("id", "not in", done.ids)]))
        taken, rows, left, why = self._taken(self._team(), start, stop + timedelta(days=1)), [], [], "over" if stop <= now else "there" if old else "empty"
        for shift in old.filtered(lambda one: one.id not in done.mapped("copied_from")):
            # The same time by the clock, also when the clocks change in between.
            here = self.with_company(shift.company_id)
            begin, end = ((here._local(moment) + timedelta(days=7)).astimezone(UTC).replace(tzinfo=None) for moment in (shift.start, shift.stop))
            same = [one for one in there if (one.name, one.start, one.stop) == (shift.name, begin, end)]
            if same:
                there.remove(max(same, key=lambda one: len(one.sudo().employee_ids & shift.employee_ids)))
                continue
            if begin <= now:
                why = "over"
                continue
            if end <= begin:  # two to three at night, on the day the clocks go forward
                left.append(_("%(shift)s (%(day)s: the clocks change then)", shift=shift.name, day=format_date(self.env, here._local(begin).date(), date_format="EEEE")))
                continue
            people = self.env["hr.employee"].sudo()
            for person in shift.employee_ids.filtered("active"):
                against = self._in_the_way(taken[person.id], begin, end)
                if against:
                    left.append(f"{person.name} ({format_date(self.env, here._local(begin).date(), date_format='EEEE')}: {against[0]})")
                else:
                    people += person
                    taken[person.id].append({"start": begin, "stop": end, "kind": "shift", "what": shift.name, "id": 0})
            rows.append({"name": shift.name, "note": shift.note, "start": begin, "stop": end, "needed": shift.needed, "is_open": shift.is_open,
                         "company_id": shift.company_id.id, "copied_from": shift.id, "employee_ids": [(6, 0, people.ids)]})
        return {"ids": shifts.create(rows).ids, "left": left, "why": why}  # why: in case nothing was copied

    def _to_copy(self):
        return [("usual_id", "=", False)]

    @api.model
    def take_back(self, ids):
        """"Undo", right after adding or copying."""
        self._boss_only()
        self.env[self._shift_model()].search([("id", "in", ids), ("create_uid", "=", self.env.uid)]).unlink()

    # ------------------------------------------------------------ the usual week
    @api.model
    def usual(self):
        self._boss_only()
        rows, today, zone = defaultdict(list), self._today(), self._zone()
        for one in self.env["week.usual"].search([]):
            rows[one.employee_id.id].append({**one.read(["weekday", "hour_from", "hour_to", "name", "note", "since", "until"])[0], "color": self._color(one.name)})
        clocks = {company: self.with_company(company)._zone() for company in self.env.companies}
        return {"weeks": AHEAD // 7, "today": str(today.weekday()), "clock": zone.key, "people": [{
            "id": person.id, "name": person.name, "job": person.job_title or "", "usual": rows[person.id],
            "clock": "" if clocks[person.company_id] == zone else clocks[person.company_id].key,
            "hours": round(sum(row["hour_to"] - row["hour_from"] for row in rows[person.id] if (row["since"] or today) <= today <= (row["until"] or today)), 1)} for person in self._team()]}

    @api.model
    def save_usual(self, vals, number=None, days=None):
        """One line of it, on one weekday or on several at once."""
        self._boss_only()
        usual = self.env["week.usual"]
        if vals.get("employee_id"):
            self._person(vals["employee_id"])
        if number:
            usual.browse(number).exists().write(vals)
        else:
            usual.create([{**vals, "weekday": day} for day in days])

    @api.model
    def drop_usual(self, number):
        self._boss_only()
        self.env["week.usual"].browse(number).exists().unlink()
