from odoo import api, fields, models


class Job(models.Model):
    _inherit = "staff.bridge.job"

    kind = fields.Selection(selection_add=[("points", "Points")], ondelete={"points": "cascade"})

    @api.model
    def _hook_kinds(self):
        """Whatever was saved over there, we ask for the whole picture. It is small, and the action is the only thing we may ask."""
        return {**super()._hook_kinds(), "x_points_person": "points", "x_points_offer": "points"}

    @api.model
    def _hook_jobs(self, model):
        return super()._hook_jobs(model) + (["points"] if model == "event.registration" else [])

    def _work(self):
        return self.env["staff.points"].sudo()._bridge_look() if self.kind == "points" else super()._work()

    @api.model
    def _comparisons(self):
        return {**super()._comparisons(), "Points": self.env["staff.points"].sudo()._bridge_compare}
