"""What can be switched off or set, and the address that is printed on the labels."""
from odoo import api, fields, models

from .stock import SOON


class ResCompany(models.Model):
    _inherit = "res.company"

    supply_morning = fields.Date("Last Morning Message About Supplies", readonly=True)


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    supplies_everybody = fields.Boolean("Everybody counts and takes deliveries in", config_parameter="easy_supplies.everybody", default=True)
    supplies_morning = fields.Boolean("Message in the morning", config_parameter="easy_supplies.morning", default=True)
    supplies_soon = fields.Integer("Say it so many days before", config_parameter="easy_supplies.soon", default=SOON)
    supplies_address = fields.Char("Address on the shelf labels", compute="_compute_supplies_address")
    supplies_address_is_local = fields.Boolean(compute="_compute_supplies_address")

    @api.depends("company_id")
    def _compute_supplies_address(self):
        address = self.env["ir.config_parameter"].sudo().get_str("web.base.url")
        for settings in self:
            settings.supplies_address = address
            settings.supplies_address_is_local = any(name in address for name in ("//localhost", "//127.", "//0.0.0.0"))
