from odoo import api, fields, models
from odoo.exceptions import UserError


class Employee(models.Model):
    _inherit = "hr.employee"

    text_number = fields.Char("Texts go to", copy=False, readonly=True, groups="hr.group_hr_user")
    text_since = fields.Datetime("Said yes", copy=False, readonly=True, groups="hr.group_hr_user")

    @api.model_create_multi
    def create(self, vals_list):
        defaults = {name: self.env.context.get(f"default_{name}") for name in ("text_number", "text_since")}
        self._only_themselves([*vals_list, defaults])
        return super().create(vals_list)

    def write(self, vals):
        self._only_themselves([vals])
        return super().write(vals)

    def _only_themselves(self, vals_list):
        """A yes has to come from the person. "My texts" writes it as the system, nobody else can."""
        if not self.env.su and any(vals.get("text_number") or vals.get("text_since") for vals in vals_list):
            raise UserError("Only the person themselves can say yes to texts, under Texts > My texts.")

    def _texts_off(self, why):
        """No more texts, also not the ones that are still waiting here."""
        people = self.sudo()
        people.write({"text_number": False, "text_since": False})
        self.env["staff.text"].sudo().search([("employee_id", "in", people.ids), ("state", "=", "waiting")])._end("dropped", why)
