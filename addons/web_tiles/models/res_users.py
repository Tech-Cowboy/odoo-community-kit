from odoo import fields, models


class ResUsersSettings(models.Model):
    _inherit = "res.users.settings"  # the browser knows all of these from the start, as user.settings

    tiles_home = fields.Boolean("Home screen", default=True)
    tiles_order = fields.Char("Own order of the tiles", help="The apps, by the external IDs of their menus, with commas between them.")


class ResUsers(models.Model):
    _inherit = "res.users"

    tiles_home = fields.Boolean(
        related="res_users_settings_id.tiles_home", readonly=False, user_writeable=True,
        help="Odoo opens with every app as a tile. Without it you have the small menu at the top left, as before.")
