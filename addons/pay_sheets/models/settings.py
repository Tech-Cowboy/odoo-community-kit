from odoo import fields, models
from odoo.tools.misc import get_lang

RULES = [("none", "None. All hours are regular"), ("week", "Over 40 hours a week (US federal)"),
         ("california", "California: over 8 hours a day, 40 a week, 12 a day, and the seventh day")]
WEEKDAYS = [("1", "Monday"), ("2", "Tuesday"), ("3", "Wednesday"), ("4", "Thursday"), ("5", "Friday"), ("6", "Saturday"), ("7", "Sunday")]


class ResCompany(models.Model):
    _inherit = "res.company"

    # Empty until somebody chooses: a guess here would quietly pay people wrong.
    pay_rule = fields.Selection(RULES, "Overtime rule")
    pay_week_start = fields.Selection(WEEKDAYS, "First day of the workweek", required=True, default=lambda self: get_lang(self.env).week_start or "1")
    pay_period = fields.Selection([("week", "Every week"), ("two_weeks", "Every two weeks"), ("half_month", "Twice a month"), ("month", "Every month")],
                                  "Pay period", required=True, default="two_weeks")


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    pay_rule = fields.Selection(related="company_id.pay_rule", readonly=False)
    pay_week_start = fields.Selection(related="company_id.pay_week_start", readonly=False)
    pay_period = fields.Selection(related="company_id.pay_period", readonly=False)
