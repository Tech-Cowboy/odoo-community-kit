from odoo import api, fields, models
from odoo.exceptions import UserError


class Employee(models.Model):
    _inherit = "hr.employee"

    text_number = fields.Char("Texts go to", copy=False, readonly=True, groups="hr.group_hr_user")
    text_since = fields.Datetime("Said yes", copy=False, readonly=True, groups="hr.group_hr_user")

    @api.model_create_multi
    def create(self, values_list):
        self._only_themselves(values_list)
        return super().create(values_list)

    def write(self, values):
        self._only_themselves([values])
        return super().write(values)

    def _only_themselves(self, values_list):
        """A yes has to come from the person. "My texts" writes it as the system, nobody else can."""
        if not self.env.su and any(values.get("text_number") or values.get("text_since") for values in values_list):
            raise UserError("Only the person themselves can say yes to texts, under Texts > My texts.")

    def _texts_off(self, why):
        """No more texts, also not the ones that are still waiting here."""
        people = self.sudo()
        people.write({"text_number": False, "text_since": False})
        self.env["staff.text"].sudo().search([("employee_id", "in", people.ids), ("state", "=", "waiting")])._end("dropped", why)
