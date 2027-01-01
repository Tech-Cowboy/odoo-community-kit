"""A line in the settings of CRM, because that is where people look first."""
from odoo import api, fields, models


class Settings(models.TransientModel):
    _inherit = "res.config.settings"

    highlevel_state = fields.Selection(
        [("new", "Not connected"), ("choose", "Connected"), ("on", "Running"), ("paused", "Paused")], compute="_compute_highlevel_state")

    @api.depends("company_id")
    def _compute_highlevel_state(self):
        for settings in self:
            settings.highlevel_state = self.env["highlevel.account"].sudo()._the_one().state or "new"
