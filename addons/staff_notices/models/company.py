from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class Company(models.Model):
    _inherit = "res.company"

    notice_bar = fields.Boolean("Notices at the top of every page", default=True)
    notice_texts = fields.Selection([("off", "No texts"), ("practice", "Practice: nothing really goes out"), ("on", "Send texts")], "Notices as texts", default="off", required=True)
    notice_text_from = fields.Integer("Texts from", default=8)
    notice_text_to = fields.Integer("Texts until", default=20)

    @api.constrains("notice_text_from", "notice_text_to")
    def _check_notice_hours(self):
        if any(not 0 <= company.notice_text_from < company.notice_text_to <= 24 for company in self):
            raise ValidationError(_("Texts need two full hours between 0 and 24, and the first one has to come first."))


class Settings(models.TransientModel):
    _inherit = "res.config.settings"

    notice_bar = fields.Boolean(related="company_id.notice_bar", readonly=False)
    notice_texts = fields.Selection(related="company_id.notice_texts", readonly=False)
    notice_text_from = fields.Integer(related="company_id.notice_text_from", readonly=False)
    notice_text_to = fields.Integer(related="company_id.notice_text_to", readonly=False)
    notice_tz = fields.Selection(related="company_id.tz", readonly=False)
