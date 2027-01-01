"""A meal break is time off the clock: whoever starts one clocks out, with a mark, and clocks in again afterwards. So Odoo's own hours are
right in every list and report, also after this package is gone. The mark only says that somebody meant to come back."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo import api, fields, models
from odoo.tools.date_utils import sum_intervals

from .rules import Stretch, join, shifts


class HrAttendance(models.Model):
    _inherit = "hr.attendance"

    # Odoo writes what the clock says with "in_" or "out_" in front, so the clock only has to say {"break": True}
    out_break = fields.Boolean("Left for a break", readonly=True, tracking=True, help="They went on a break and meant to come back.")
    break_told = fields.Boolean("Reminded of the break", readonly=True)
    rest_ids = fields.One2many("clock.rest", "attendance_id", "Short breaks")

    @api.model
    def _stretches(self, people, since, until=None):
        """The time at work, {employee id: [Stretch, ...]}, as far as the reader may see it. Not what a manager refused, and not what Odoo
        writes down by itself for hours that are missing."""
        domain = [("employee_id", "in", people.ids)] if people is not None else []
        found = {}
        for part in self.search([
                *domain, "|", ("check_out", "=", False), ("check_out", ">", since), ("check_in", "<", until or fields.Datetime.now() + timedelta(days=1)),
                ("state", "!=", "refused"), ("in_mode", "!=", "technical")], order="check_in").sudo():
            # Not every manager may look up the kinds of time, so this comes after the search.
            if part.work_entry_type_id.count_as == "working_time" and part.time_rule_id.threshold_operator != "less_than":
                found.setdefault(part.employee_id.id, []).append(Stretch(
                    part.check_in, part.check_out or None, timedelta(hours=part.break_duration), part.out_break, part.break_told, bool(part.source_attendance_id), part.ids))
        return {person: join(parts) for person, parts in found.items()}

    def write(self, vals):
        """Whoever leaves while a short break is running doesn't come back from it. With "skip_time_rules", nobody leaves: Odoo cuts an entry
        into parts, or tries out a time before it writes the right one."""
        answer = super().write(vals)
        if vals.get("check_out") and not self.env.context.get("skip_time_rules"):
            left = fields.Datetime.to_datetime(vals["check_out"])
            for rest in self.env["clock.rest"].sudo().search([("attendance_id", "in", self.ids), ("stop", "=", False)]):
                rest.stop = max(rest.start, left)
        return answer

    def _break_over(self, since, came):
        """Somebody is back from the break with this mark. If it took so long that they counted as gone, it was none, and the mark goes: with
        it, they would stay in the list of those who never came back."""
        if came - since >= self.employee_id.company_id._break_rules()[2]:
            self.out_break = False

    def _update_tolerance_state(self):
        """Odoo can validate a day by itself if it's close to the plan. It looks at each time that somebody clocked in and out, and half a day
        is never close to the plan of a day. So a shift with a meal break in it is looked at as a whole."""
        super()._update_tolerance_state()
        for hours in self.sudo().filtered(lambda one: one.state == "draft" and one.check_out and not one.out_break and not one.time_rule_id):
            person, company = hours.employee_id, hours.employee_id.company_id
            if company.attendance_validation != "tolerance_validation":
                continue
            stretches = hours._stretches(person, hours.check_in - timedelta(days=1)).get(person.id, [])
            shift = next((shift for shift in shifts(stretches, company._break_rules()[2]) if any(hours.id in one.ids for one in shift)), [])
            if not any(one.to_break for one in shift):
                continue
            parts = self.sudo().browse([number for one in shift for number in one.ids])
            day, zone = parts[0].date, ZoneInfo(person._get_tz())
            planned = sum_intervals(person._get_expected_attendances(datetime.combine(day, time.min, zone), datetime.combine(day, time.max, zone)))
            worked = sum((one.stop - one.start for one in shift), timedelta(0)).total_seconds() / 3600
            if abs(worked - planned) <= company.attendance_validation_tolerance:
                parts.filtered(lambda one: one.state == "draft" and (one.out_break or one == hours)).with_context(tracking_disable=True).write({"state": "validated"})
