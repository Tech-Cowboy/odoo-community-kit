from odoo import fields, models


class ResUsers(models.Model):
    _inherit = "res.users"

    # Everybody may change this alone, in My Preferences. It only changes how screens look, never what is in them.
    tidy_screens = fields.Boolean(
        "Tidy screens", default=True, user_writeable=True,
        help="Boards, lists and forms that are easier to read. Without the tick you see Odoo's own screens again.")
