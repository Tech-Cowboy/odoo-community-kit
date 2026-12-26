from odoo import fields, models


class Settings(models.TransientModel):
    _inherit = "res.config.settings"

    bridge_points_action = fields.Integer("Points: number of the server action", config_parameter="bridge_points.action")
