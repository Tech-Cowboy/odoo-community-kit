from odoo import api, fields, models

from .res_company import PLACES


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    def _phone_bar_domain(self):
        """What can stand on the bar: the apps and pages that whoever chooses has in the menu too."""
        menus = self.env["ir.ui.menu"]._phone_bar_menus()
        apps = menus["root"]["children"]
        return [("id", "in", [number for number, menu in menus.items() if number in apps or menu.get("action_id")])]

    phone_bar_1_id = fields.Many2one(related="company_id.phone_bar_1_id", readonly=False, domain=_phone_bar_domain)
    phone_bar_2_id = fields.Many2one(related="company_id.phone_bar_2_id", readonly=False, domain=_phone_bar_domain)
    phone_bar_3_id = fields.Many2one(related="company_id.phone_bar_3_id", readonly=False, domain=_phone_bar_domain)
    phone_bar_4_id = fields.Many2one(related="company_id.phone_bar_4_id", readonly=False, domain=_phone_bar_domain)
    # What an empty place shows on the phones, in gray, so that nobody has to guess.
    phone_bar_1_free = fields.Char(compute="_compute_phone_bar_free")
    phone_bar_2_free = fields.Char(compute="_compute_phone_bar_free")
    phone_bar_3_free = fields.Char(compute="_compute_phone_bar_free")
    phone_bar_4_free = fields.Char(compute="_compute_phone_bar_free")

    @api.depends(*PLACES)
    def _compute_phone_bar_free(self):
        for settings in self:
            places = settings.company_id._phone_bar_places([settings[place].id for place in PLACES])
            names = self.env["ir.ui.menu"].browse(places[:4]).mapped("name")
            for place, name in zip(PLACES, [*names, "", "", "", ""]):
                settings[place.replace("_id", "_free")] = name
