from odoo import api, fields, models


class PaySheetLine(models.Model):
    _name = "pay.sheet.line"
    _description = "Hours of One Person"
    _order = "sheet_id, employee_id"

    sheet_id = fields.Many2one("pay.sheet", required=True, ondelete="cascade", index=True)
    employee_id = fields.Many2one("hr.employee", "Name", required=True, ondelete="restrict", index=True)
    days = fields.Json(readonly=True)  # {"2026-03-02": [regular, overtime, double time, time off]}, in minutes
    kinds = fields.Json(readonly=True)  # {"Sick": 480}, time off in minutes
    premiums = fields.Integer("Meal breaks", readonly=True,
                              help="Days with a meal break that was missed or came late. In California each can cost an extra hour of pay.")
    regular_hours = fields.Float("Regular", compute="_compute_hours", store=True)
    overtime_hours = fields.Float("Overtime", compute="_compute_hours", store=True)
    double_hours = fields.Float("Double time", compute="_compute_hours", store=True)
    off_hours = fields.Float("Time off", compute="_compute_hours", store=True)

    _once = models.Constraint("UNIQUE (sheet_id, employee_id)", "Everybody is on a pay sheet once.")

    @api.depends("days")
    def _compute_hours(self):
        for line in self:
            line.regular_hours, line.overtime_hours, line.double_hours, line.off_hours = (minutes / 60 for minutes in line._minutes())

    def _minutes(self):
        """[regular, overtime, double time, time off] of the whole pay period."""
        return [sum(parts) for parts in zip(*(self.days or {}).values())] or [0, 0, 0, 0]
