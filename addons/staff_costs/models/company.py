from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    # No number here on purpose: the official one changes, and an old one would be worse than none.
    cost_rate = fields.Float("Paid for each mile or kilometer", digits=(8, 3))
    cost_unit = fields.Selection([("mile", "mile"), ("km", "kilometer")], "Distances in", default="mile", required=True)


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    cost_rate = fields.Float(related="company_id.cost_rate", readonly=False)
    cost_unit = fields.Selection(related="company_id.cost_unit", readonly=False, required=True)
