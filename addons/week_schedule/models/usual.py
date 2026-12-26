"""What everybody does every week. The schedule of the coming weeks is filled in from it, and what a manager changes there stays changed."""
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

WEEKDAYS = [("0", "Monday"), ("1", "Tuesday"), ("2", "Wednesday"), ("3", "Thursday"), ("4", "Friday"), ("5", "Saturday"), ("6", "Sunday")]
AHEAD = 28  # days that are filled in


class WeekUsual(models.Model):
    _name = "week.usual"
    _description = "Usual Shift"
    _order = "employee_id, weekday, hour_from"

    employee_id = fields.Many2one("hr.employee", "Who", required=True, index=True, ondelete="cascade")
    company_id = fields.Many2one(related="employee_id.company_id", store=True, index=True)
    weekday = fields.Selection(WEEKDAYS, "Day", required=True)
    hour_from = fields.Float("From", required=True, default=9)
    hour_to = fields.Float("To", required=True, default=17)
    name = fields.Char("Role", required=True)
    note = fields.Char()
    since = fields.Date("First day", help="From now on if empty.")
    until = fields.Date("Last day", help="No end if empty.")
    tz = fields.Char("Time zone", default=lambda self: str(self.env["week.schedule"]._zone()), readonly=True)
    left_out = fields.Json(copy=False)  # days on which a manager deleted this from the schedule

    _hours = models.Constraint("CHECK (hour_from >= 0 AND hour_to <= 24 AND hour_to > hour_from)", "A shift has to end after it starts, on the same day.")

    @api.constrains("employee_id", "weekday", "hour_from", "hour_to", "since", "until")
    def _check_once(self):
        for one in self:
            others = self.search([("id", "!=", one.id), ("employee_id", "=", one.employee_id.id), ("weekday", "=", one.weekday),
                                  ("hour_from", "<", one.hour_to), ("hour_to", ">", one.hour_from)])
            for other in others:
                if (not one.until or not other.since or other.since <= one.until) and (not other.until or not one.since or one.since <= other.until):
                    raise ValidationError(_("%(who)s already has %(shift)s at that time on %(day)s.", who=one.employee_id.name, shift=other.name, day=dict(WEEKDAYS)[one.weekday]))

    @api.model_create_multi
    def create(self, vals_list):
        usual = super().create(vals_list)
        usual._fill()
        return usual

    def write(self, vals):
        result = super().write(vals)
        if "employee_id" in vals:
            self.check_access("write")  # nobody puts something into the week of a company that isn't theirs
        if set(vals) - {"left_out"}:
            self._fill()
        return result

    def unlink(self):
        """The coming shifts made from this go too, but not what a manager has changed since."""
        self.env["week.schedule"]._shifts().search([("usual_id", "in", self.ids), ("by_hand", "=", False), ("start", ">", fields.Datetime.now())]).unlink()
        return super().unlink()

    def _moments(self, day):
        """When it is on that day by the clock of the company it is for, as the database keeps it."""
        zone = self.company_id.tz if self.company_id.tz not in (False, "UTC") else self.tz  # see _zone
        midnight = datetime.combine(day, time(), ZoneInfo(zone or "UTC"))
        return tuple((midnight + timedelta(hours=hour)).astimezone(UTC).replace(tzinfo=None) for hour in (self.hour_from, self.hour_to))

    def _days(self, today):
        """{day: when} for the coming weeks, without the days on which a manager deleted it."""
        found, now = {}, fields.Datetime.now()
        for day in (today + timedelta(days=number) for number in range(AHEAD)):
            if str(day.weekday()) == self.weekday and str(day) not in (self.left_out or []) and (not self.since or day >= self.since) and (not self.until or day <= self.until):
                start, stop = self._moments(day)
                if now < start < stop:  # two to three at night is no time at all on the day the clocks go forward
                    found[day] = start, stop
        return found

    def _fill(self):
        """Every company has its own clock, and its own today."""
        for company, usual in self.sudo().grouped("company_id").items():
            usual.with_company(company)._fill_company()

    def _fill_company(self):
        """Make the coming weeks as this says. What nobody touched is changed where it differs, not deleted and made again: with texts or with
        Enterprise, every new shift is a message to somebody and a record over there. What is missing is added, but not on days on which
        somebody is off or has another shift. Time off that was approved later leaves the shift there with nobody on it, for all to see."""
        schedule = self.env["week.schedule"]
        shifts, today, usual = schedule._shifts(), schedule._today(), self.filtered("employee_id.active")
        there = shifts.search([("usual_id", "in", usual.ids), ("usual_day", ">=", today)]).grouped("usual_id")
        taken = schedule._taken(usual.employee_id, *schedule._range(today, AHEAD + 1))
        gone, rows = shifts, []
        for one in usual:
            who, days, mine = one.employee_id, one._days(today), there.get(one, shifts)
            touched = mine.filtered(lambda shift: shift.by_hand or shift.start <= fields.Datetime.now())
            for shift in touched:
                days.pop(shift.usual_day, None)
            for shift in mine - touched:
                for person in who | shift.employee_ids:
                    taken[person.id] = [row for row in taken[person.id] if (row["kind"], row["id"]) != ("shift", shift.id)]
                week = schedule._week_of(shift.usual_day)
                day = shift.usual_day if shift.usual_day in days else next((day for day in days if schedule._week_of(day) == week), None)
                start, stop = days.pop(day, (None, None))
                clash = {row["kind"] for row in taken[who.id] if day and row["start"] < stop and row["stop"] > start}
                if not day or "shift" in clash and ((shift.start, shift.stop) != (start, stop) or shift.employee_ids - who):
                    gone |= shift
                    continue
                people = who.browse() if "off" in clash or "shift" in clash and not shift.employee_ids else who
                vals = {"name": one.name, "note": one.note, "start": start, "stop": stop, "usual_day": day}
                vals = {name: value for name, value in vals.items() if (shift[name] or False) != (value or False)}
                if shift.employee_ids != people:
                    vals["employee_ids"] = [(6, 0, people.ids)]
                if vals:
                    shift.write(vals)
                if people:
                    taken[who.id].append({"start": start, "stop": stop, "kind": "shift", "what": one.name, "id": shift.id})
            for day, (start, stop) in days.items():
                if any(row["start"] < stop and row["stop"] > start and row["kind"] != "asked" for row in taken[who.id]):
                    continue
                taken[who.id].append({"start": start, "stop": stop, "kind": "shift", "what": one.name, "id": 0})
                rows.append({"name": one.name, "note": one.note, "start": start, "stop": stop, "employee_ids": [(6, 0, who.ids)], "usual_id": one.id, "usual_day": day})
        gone.unlink()
        shifts.create(rows)

    @api.model
    def _cron_fill(self):
        """Every night one more day. Whoever has left or is off by now is taken off what is ahead."""
        self.env["hr.employee"].sudo().search([("active", "=", False)])._off_the_schedule()
        self.search([])._fill()
