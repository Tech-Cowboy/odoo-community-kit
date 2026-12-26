from odoo import fields, models


class ResUsersSettings(models.Model):
    _inherit = "res.users.settings"  # the browser knows all of these from the start, as user.settings

    phone_bar = fields.Boolean("Phone bar", default=True)
    phone_bar_places = fields.Char("Own places on the phone bar", help="The IDs of four menus, with commas between them.")


class ResUsers(models.Model):
    _inherit = "res.users"

    phone_bar = fields.Boolean(
        related="res_users_settings_id.phone_bar", readonly=False, user_writeable=True,
        help="Four places and all your apps at the bottom of a phone, under your thumb. Hold a place to put something else there.")
