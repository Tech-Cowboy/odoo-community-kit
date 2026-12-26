from odoo import _, fields, models
from odoo.exceptions import AccessError


class HrAttendance(models.Model):
    """In a new Odoo everybody may change their own times. Whoever does must not be able to answer the questions that a pay sheet asks about them."""
    _inherit = "hr.attendance"

    pay_checked = fields.Char("Looked at for pay", copy=False, readonly=True, groups="pay_sheets.group_pay_manager",
                              help="The times that a manager said are right, although they look unusual. With other times the question comes back.")

    def write(self, vals):
        """Odoo writes down when it clocked somebody out by itself. A pay sheet asks about that, so it is not for everybody to take away."""
        by_itself = "out_mode" in vals and "auto_check_out" in self.sudo().mapped("out_mode")
        if by_itself and not self.env.su and not self.env.user.has_group("pay_sheets.group_pay_manager"):
            raise AccessError(_("Odoo clocked out here, and only whoever approves hours can change that."))
        return super().write(vals)
