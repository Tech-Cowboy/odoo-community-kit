from odoo import api, fields, models
from odoo.exceptions import ValidationError


class Settings(models.TransientModel):
    _inherit = "res.config.settings"

    texts_live = fields.Boolean("Really send texts", config_parameter="bridge_texts.live")
    texts_from = fields.Integer("Texts from", config_parameter="bridge_texts.from", default=8)
    texts_to = fields.Integer("Texts until", config_parameter="bridge_texts.to", default=20)
    texts_tz = fields.Selection(related="company_id.tz", readonly=False)

    @api.constrains("texts_from", "texts_to")
    def _check_texts_hours(self):
        for settings in self:
            if not 1 <= settings.texts_from < settings.texts_to <= 24:
                raise ValidationError("Texts need full hours between 1 and 24, and the first one has to come first.")
