from odoo import models


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    def _load_menus_blacklist(self):
        """Odoo shows "Management" only to those who may validate everybody's hours. An approver of a few people finds "Forgot the clock" one
        step higher up instead. Nobody needs it in both places."""
        hidden = super()._load_menus_blacklist()
        if self.env.user.has_group("hr_attendance.group_hr_attendance_user") and (menu := self.env.ref("clock_in_place.menu_said_approver", raise_if_not_found=False)):
            hidden.append(menu.id)
        return hidden
