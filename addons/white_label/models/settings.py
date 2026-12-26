from odoo import api, fields, models

from . import pictures


class Settings(models.TransientModel):
    """Settings > Your brand. The labels are long because Odoo wants them to differ from those of all other apps; the page has shorter ones."""
    _inherit = "res.config.settings"

    brand_id = fields.Many2one("white.label", "Your brand", default=lambda self: self.env["white.label"]._get(), readonly=True)
    brand_in_use = fields.Boolean("Your brand: use it", related="brand_id.in_use", readonly=False)
    brand_name = fields.Char("Your brand: name", related="brand_id.name", readonly=False)
    brand_logo = fields.Image("Your brand: logo", related="brand_id.logo", readonly=False)
    brand_logo_is_light = fields.Boolean("Your brand: light logo", compute="_compute_brand_logo_is_light")  # for the preview, before anything is saved
    brand_icon = fields.Image("Your brand: icon", related="brand_id.icon", readonly=False)
    brand_main_color = fields.Char("Your brand: main color", related="brand_id.main_color", readonly=False)
    brand_accent_color = fields.Char("Your brand: accent color", related="brand_id.accent_color", readonly=False)
    brand_panel_color = fields.Char("Your brand: login page color", related="brand_id.panel_color", readonly=False)
    brand_panel_image = fields.Image("Your brand: login page picture", related="brand_id.panel_image", readonly=False)
    brand_login_text = fields.Char("Your brand: login page text", related="brand_id.login_text", readonly=False)
    brand_footer = fields.Char("Your brand: footer line", related="brand_id.footer", readonly=False)
    brand_support = fields.Char("Your brand: help address", related="brand_id.support", readonly=False)
    brand_assistant = fields.Char("Your brand: assistant", related="brand_id.assistant", readonly=False)

    @api.depends("brand_logo")
    def _compute_brand_logo_is_light(self):
        for settings in self:
            settings.brand_logo_is_light = pictures.is_light(settings.brand_logo.content)
