from odoo import api, models


class StaffShift(models.Model):
    _name = "staff.shift"
    _inherit = ["staff.shift", "week.planned"]


class WeekSchedule(models.AbstractModel):
    _inherit = "week.schedule"

    @api.model
    def _shift_model(self):
        return "staff.shift"

    def _to_copy(self):
        """What Enterprise planned is planned again over there."""
        return [*super()._to_copy(), ("planned", "=", False)]
