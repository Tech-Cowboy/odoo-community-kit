"""Noticing that a job is about to remove something, for every kind of record a bridge package adds.

While the queue looks at a job for the first time, removing a record that belongs to the bridge stops the job instead. Records of the
bridge are those that have a `bridge_agreed` field, as employees and shifts do."""
from odoo import models


class Removal(BaseException):
    """Not an Exception, because the queue catches those and would count this as a failed try."""


def looks(env):
    """Is this the first look at a job? What ends in an everyday way doesn't count as a removal: a lead that is lost, an applicant who is
    refused, a follow-up that is done. The package that does it says so with bridge_ended."""
    return env.context.get("bridge_look") and not env.context.get("bridge_ended")


class Base(models.AbstractModel):
    _inherit = "base"

    def _bridge_stop_removal(self):
        if self and "bridge_agreed" in self._fields and looks(self.env):
            raise Removal(", ".join(self.mapped("display_name"))[:200])

    def unlink(self):
        self._bridge_stop_removal()
        return super().unlink()

    def write(self, vals):
        if vals.get("active") is False:
            self._bridge_stop_removal()
        return super().write(vals)


class Enterprise(models.AbstractModel):
    _inherit = "staff.bridge.enterprise"

    def _ask(self, model, method, **values):
        """The same for what we would remove over there."""
        gone = method in ("unlink", "action_archive") or method == "write" and values.get("vals", {}).get("active") is False
        if gone and looks(self.env):
            raise Removal(f"{model} {', '.join(map(str, values.get('ids', [])))}, in Enterprise"[:200])
        return super()._ask(model, method, **values)
