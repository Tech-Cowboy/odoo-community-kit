"""What a record here knows about its other half in Enterprise is for the bridge alone.

The bridge writes with its key to the number that stands at a record, and reads from it. Whoever could put another number there would reach every
record that the key reaches. `readonly` only closes the form: over Odoo's API, everybody who may change a record could change that number too."""
from odoo import models


class Guard(models.AbstractModel):
    """For models with such fields. People can read what begins with bridge_, and only the bridge itself (as the superuser) can write it."""
    _name = "bridge.guard"
    _description = "What only the bridge may write"

    def _has_field_access(self, field, operation):
        return super()._has_field_access(field, operation) and (operation == "read" or self.env.su or not field.name.startswith("bridge_"))
