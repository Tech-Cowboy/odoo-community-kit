from odoo import api, fields, models
from odoo.exceptions import UserError

from .words import LONGEST, parts, plain


class StaffTextCompose(models.TransientModel):
    _name = "staff.text.compose"
    _description = "Write a Text"

    employee_ids = fields.Many2many("hr.employee", string="To", required=True)
    words = fields.Text("Message", required=True)
    urgent = fields.Boolean("Can't wait until morning")
    preview = fields.Text("What they get", compute="_compute_preview")
    size = fields.Char("Length", compute="_compute_preview")
    without = fields.Char("Won't get it", compute="_compute_without")
    practice = fields.Boolean(compute="_compute_practice")

    @api.model
    def default_get(self, names):
        """From the list of employees: whoever is ticked there."""
        values = super().default_get(names)
        if self.env.context.get("active_model") == "hr.employee":
            values["employee_ids"] = [(6, 0, self.env.context.get("active_ids") or [])]
        return values

    @api.depends("words")
    def _compute_preview(self):
        for text in self:
            text.preview = self.env["staff.text"]._body(text.words, cut=False)
            length, count = len(text.preview), parts(text.preview)
            text.size = f"{length} of {LONGEST} characters. The phone company counts {count} text{'s' if count > 1 else ''} per person."

    @api.depends("employee_ids")
    def _compute_without(self):
        for text in self:
            names = text.employee_ids.filtered(lambda person: not person.text_number).mapped("name")
            text.without = f"{', '.join(names)} {'have' if len(names) > 1 else 'has'} not said yes to texts." if names else False

    def _compute_practice(self):
        self.practice = not self.env["ir.config_parameter"].sudo().get_bool("bridge_texts.live")

    def action_send(self):
        self.ensure_one()
        self.env["staff.text"].check_access("write")
        if not plain(self.words):
            raise UserError("There are no letters in this message that every phone can show.")
        if len(self.preview) > LONGEST:
            raise UserError(f"This is {len(self.preview) - LONGEST} characters too long.")
        self.env["staff.text"]._tell(self.employee_ids, self.words, urgent=self.urgent)
        return {**self.env["ir.actions.act_window"]._for_xml_id("bridge_texts.action_texts"), "target": "main"}
