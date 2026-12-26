from odoo import _, fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    review_question_1 = fields.Char("First question", translate=True, default=lambda self: _("What are you proud of since we last talked?"))
    review_question_2 = fields.Char("Second question", translate=True, default=lambda self: _("What would you like to learn or try?"))
    review_question_3 = fields.Char("Third question", translate=True, default=lambda self: _("What gets in your way, and how can we help?"))


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    review_question_1 = fields.Char(related="company_id.review_question_1", readonly=False)
    review_question_2 = fields.Char(related="company_id.review_question_2", readonly=False)
    review_question_3 = fields.Char(related="company_id.review_question_3", readonly=False)
