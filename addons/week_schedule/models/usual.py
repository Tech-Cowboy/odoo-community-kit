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
        if set(vals) - {"left_out"}:
            self._clear()
            self._fill()
        return result

    def unlink(self):
        self._clear()
        return super().unlink()

    def _clear(self):
        """Take the coming shifts made from this off the schedule, but not what a manager has changed since."""
        self.env["week.schedule"]._shifts().search([("usual_id", "in", self.ids), ("by_hand", "=", False), ("start", ">", fields.Datetime.now())]).unlink()

    def _moments(self, day):
        """When it is on that day by the company's clock, as the database keeps it."""
        zone = self.env.company.tz if self.env.company.tz not in (False, "UTC") else self.tz  # see _zone
        midnight = datetime.combine(day, time(), ZoneInfo(zone or "UTC"))
        return tuple((midnight + timedelta(hours=hour)).astimezone(UTC).replace(tzinfo=None) for hour in (self.hour_from, self.hour_to))

    def _fill(self):
        """Put it on the schedule of the coming weeks, but not on days on which somebody is off or has another shift, and not where a
        manager deleted it."""
        schedule, now = self.env["week.schedule"], fields.Datetime.now()
        shifts, today, usual = schedule._shifts(), schedule._today(), self.sudo().filtered("employee_id.active")
        there = {(shift.usual_id.id, shift.usual_day) for shift in shifts.search([("usual_id", "in", usual.ids), ("usual_day", ">=", today)])}
        taken = schedule._taken(usual.employee_id, *schedule._range(today, AHEAD + 1))
        rows = []
        for one in usual:
            for day in (today + timedelta(days=number) for number in range(AHEAD)):
                if str(day.weekday()) != one.weekday or (one.id, day) in there or str(day) in (one.left_out or []):
                    continue
                if one.since and day < one.since or one.until and day > one.until:
                    continue
                start, stop = one._moments(day)
                if start <= now or any(row["start"] < stop and row["stop"] > start and row["kind"] != "asked" for row in taken[one.employee_id.id]):
                    continue
                taken[one.employee_id.id].append({"start": start, "stop": stop, "kind": "shift", "what": one.name, "id": 0})
                rows.append({"name": one.name, "note": one.note, "start": start, "stop": stop, "employee_ids": [(6, 0, one.employee_id.ids)], "usual_id": one.id, "usual_day": day})
        return shifts.create(rows)

    @api.model
    def _cron_fill(self):
        """Every night one more day."""
        self.search([])._fill()
