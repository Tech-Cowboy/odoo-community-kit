from odoo import models


class Attachment(models.Model):
    _inherit = "ir.attachment"

    def write(self, vals):
        """Papers and expenses have a line in ir.access.csv that keeps their files from being changed past the record they belong to. Odoo looks
        at it before a change. Another file could still be put in the place of a signed one, so here it is looked at once more afterwards."""
        done = super().write(vals)
        if not self.env.su and {"res_model", "res_field", "res_id"} & set(vals):
            self.check_access("write")
        return done
