from datetime import UTC

from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    def _clock_today(self, place):
        """All that ended today, by the clock on that wall. Odoo's own "hours today" ends at midnight in the time zone of the employee, which
        is UTC in a new Odoo: for a nursery in Kansas that is dinner time. A night shift counts for the day on which it ends.

        Odoo cuts a long day in two, the hours of the schedule and the overtime. Here they are one day again."""
        midnight = place._local(fields.Datetime.now()).replace(hour=0, minute=0, second=0).astimezone(UTC).replace(tzinfo=None)
        ended = self.env["hr.attendance"].sudo().search([("employee_id", "=", self.id), ("check_out", ">=", midnight)])
        days = ended.mapped(lambda part: part._first_part())
        # Not what a manager refused, and not what Odoo writes down as missing.
        parts = (days | days._cut_off()).filtered(lambda part: part.state != "refused" and part.time_rule_id.threshold_operator != "less_than")
        until = max(parts.mapped("check_out"), default=False)
        return {"minutes": round(sum(parts.mapped("worked_hours")) * 60), "until": until and fields.Datetime.to_string(until)}
