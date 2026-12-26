from odoo import api, fields, models


class Job(models.Model):
    _inherit = "staff.bridge.job"

    kind = fields.Selection(selection_add=[("shift", "Shift"), ("shift_gone", "Deleted shift")], ondelete={"shift": "cascade", "shift_gone": "cascade"})

    @api.model
    def _hook_kinds(self):
        return {**super()._hook_kinds(), "planning.slot": "shift"}

    def _work(self):
        shifts = self.env["staff.shift"].sudo().with_context(from_bridge=True)
        if self.kind == "shift_gone":
            return shifts._bridge_delete_there(self.number)
        if self.kind == "shift":
            return shifts._bridge_in(self.number) if self.direction == "in" else shifts._bridge_out(self.number)
        return super()._work()

    @api.model
    def _comparisons(self):
        return {**super()._comparisons(), "Shifts": self.env["staff.shift"].sudo()._bridge_compare}
