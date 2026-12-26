from odoo import fields, models

from .job import MANY


class Settings(models.TransientModel):
    _inherit = "res.config.settings"

    bridge_many = fields.Integer("Removals without a yes", config_parameter="bridge_safety.many", default=MANY)

    def action_bridge_test(self):
        """A new key was entered: what waited for it goes out right away."""
        answer = super().action_bridge_test()
        if self.env["staff.bridge.safety"]._get("trouble"):
            self.env["staff.bridge.safety"]._reach()
        return answer
