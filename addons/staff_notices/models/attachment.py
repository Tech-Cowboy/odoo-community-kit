from odoo import models


class Attachment(models.Model):
    _inherit = "ir.attachment"

    def write(self, vals):
        """A line in ir.access.csv keeps the picture and the PDF of a notice from being changed past the notice. Odoo looks at it before a
        change. Another file could still be put in the place of one that people have confirmed, so it is looked at once more afterwards."""
        done = super().write(vals)
        if not self.env.su and {"res_model", "res_field", "res_id"} & set(vals):
            self.check_access("write")
        return done
