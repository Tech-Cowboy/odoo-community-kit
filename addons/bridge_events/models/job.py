from odoo import api, fields, models


class Job(models.Model):
    _inherit = "staff.bridge.job"

    kind = fields.Selection(selection_add=[("event", "Event"), ("guest", "Guest")], ondelete={"event": "cascade", "guest": "cascade"})

    @api.model
    def _hook_kinds(self):
        return {**super()._hook_kinds(), "event.event": "event"}

    @api.model
    def _hook_jobs(self, model):
        return super()._hook_jobs(model) + (["guest"] if model == "event.registration" else [])

    def _work(self):
        if self.kind == "event":
            return self.env["door.event"].sudo()._bridge_in(self.number)
        if self.kind == "guest":
            guests = self.env["door.guest"].sudo()
            return guests._bridge_in(self.number) if self.direction == "in" else guests._bridge_out(self.number)
        return super()._work()

    @api.model
    def _comparisons(self):
        return {**super()._comparisons(), "Events": self.env["door.event"].sudo()._bridge_compare}
