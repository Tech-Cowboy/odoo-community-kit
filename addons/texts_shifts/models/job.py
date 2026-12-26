from odoo import fields, models


class Job(models.Model):
    _inherit = "staff.bridge.job"

    kind = fields.Selection(selection_add=[("shift_text", "Text about a shift")], ondelete={"shift_text": "cascade"})

    def _work(self):
        if self.kind == "shift_text":
            return self.env["staff.shift"].sudo()._text_changes(self.number)
        return super()._work()
