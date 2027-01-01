"""The switches in the settings of Maintenance: one for each thing that works differently from Odoo's own way, and one for people without a login."""
from odoo import api, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    easy_tell = fields.Boolean("Tell people", config_parameter="easy_repairs.tell", default=True)
    easy_care = fields.Boolean("Regular care by the clock", config_parameter="easy_repairs.care", default=True)
    easy_steps = fields.Boolean("Steps are up to whoever repairs", config_parameter="easy_repairs.steps", default=True)
    easy_guests = fields.Boolean("Report without a login", config_parameter="easy_repairs.guests")
    easy_address = fields.Char("Address on the labels", compute="_compute_easy_address")
    easy_address_is_local = fields.Boolean(compute="_compute_easy_address")

    @api.depends("company_id")
    def _compute_easy_address(self):
        address = self.env["ir.config_parameter"].sudo().get_str("web.base.url")
        for settings in self:
            settings.easy_address = address
            settings.easy_address_is_local = any(name in address for name in ("//localhost", "//127.", "//0.0.0.0"))

    def set_values(self):
        """Every machine gets its key. The labels that hang there already have none, so they go on asking for a login until new ones are printed."""
        super().set_values()
        if self.easy_guests:
            self.env["maintenance.equipment"].sudo().with_context(active_test=False).search([("label_key", "=", False)])._new_keys()
