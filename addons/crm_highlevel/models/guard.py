"""What stands at a record about GoHighLevel is for the bridge alone.

The bridge writes with its key to the number that stands at a lead. Whoever could put another number there would reach every record that the
key reaches. `readonly` only closes the form: over Odoo's API, everybody who may change a lead could change that number too."""
from odoo import api, models


class Guard(models.AbstractModel):
    _name = "highlevel.guard"
    _description = "What only the bridge to GoHighLevel may write"

    def _has_field_access(self, field, operation):
        return super()._has_field_access(field, operation) and (operation == "read" or self.env.su or not field.name.startswith("highlevel_"))

    @api.model_create_multi
    def create(self, vals_list):
        """Whoever makes a record can name defaults along with it, and those aren't checked like values are."""
        clean = {name: value for name, value in self.env.context.items() if not name.startswith("default_highlevel_")}
        return super(Guard, self.with_context(clean)).create(vals_list).with_context(self.env.context)
