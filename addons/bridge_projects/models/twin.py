from odoo import api, fields, models
from odoo.tools import SQL

from odoo.addons.staff_bridge.models.enterprise import EnterpriseError

from .meet import changes, meet


class BridgeTwin(models.AbstractModel):
    """What a record needs to be the same one on both sides: the number it has over there, and what both sides looked like when they last agreed."""
    _name = "bridge.twin"
    _inherit = "bridge.guard"
    _description = "Kept the same in Enterprise"

    _along = {"start": ("deadline",), "deadline": ("start",)}  # what has to be written at the same time

    bridge_number = fields.Integer("Number in Enterprise", copy=False, readonly=True)
    bridge_agreed = fields.Json(copy=False, groups="base.group_system")

    _bridge_once = models.UniqueIndex("(bridge_number) WHERE bridge_number > 0")

    @api.model
    def _bridge_find(self, numbers):
        """Ours with these numbers, archived ones too."""
        return self.browse(self.with_context(active_test=False).search([("bridge_number", "in", list(numbers))]).ids)

    @api.model
    def _bridge_ask(self, method, model=None, **values):
        return self.env["staff.bridge.enterprise"]._ask(model or self._name, method, **values)

    def _bridge_meet(self, theirs):
        """What changed there comes here, and what changed here goes there. Says what it was."""
        self.ensure_one()
        ours = self._bridge_ours()
        agreed = self.bridge_agreed or {"here": ours, "there": ours}  # it was out of sight for a while: then what is there counts
        for_us, for_them = meet(ours, theirs, agreed)
        to_us, to_them = changes(ours, for_us, self._along), changes(theirs, for_them, self._along)
        if to_them:
            values = self._bridge_vals(to_them, theirs)
            self._bridge_lock()
            self._bridge_ask("write", ids=[self.bridge_number], vals=values, context={"mail_auto_subscribe_no_notify": True})
            # Look at what became of it over there. Only of what we wrote: if somebody changed something else in the meantime, that is still to come.
            after = self._bridge_after({**theirs, **to_them})
            theirs = {**theirs, **{name: after[name] for name in to_them}}
        if to_us:
            self.write(self._bridge_fields(to_us, ours))
        self.bridge_agreed = {"here": self._bridge_ours(), "there": theirs}
        said = [f"{', '.join(sorted(names))} {where}" for names, where in ((to_us, "taken over"), (to_them, "sent")) if names]
        return "; ".join(said) or "No change"

    def _bridge_lock(self):
        """From here on, nobody changes this record until we have noted what we send. If somebody ticked a task off just now, our note would be thrown
        away, and next time we would take what we sent ourselves for a change that was made over there. They wait for a moment instead, and Odoo then
        does what they wanted. If they were faster than us, the database says so, and this job starts again with the new values."""
        self.flush_recordset()
        self.env.cr.execute(SQL("SELECT id FROM %s WHERE id = %s FOR NO KEY UPDATE", SQL.identifier(self._table), self.id))

    def _bridge_after(self, sent):
        """How it looks over there now. If that can't be read right after writing it, we go on with what we sent."""
        try:
            return self._bridge_there(self.bridge_number) or sent
        except EnterpriseError:
            return sent

    # ------------------------------------------------------------ each kind of record says how it looks
    def _bridge_ours(self):
        """This record, in the words that both sides understand."""
        raise NotImplementedError

    @api.model
    def _bridge_there(self, number):
        """The one with this number in Enterprise, in the same words. Nothing if it is gone."""
        raise NotImplementedError

    def _bridge_fields(self, values, before):
        """Those words as values of this Odoo."""
        raise NotImplementedError

    def _bridge_vals(self, values, before):
        """Those words as values of Enterprise."""
        raise NotImplementedError


def steps(before, after, number):
    """What was added and what was taken away, the way Odoo wants to be told."""
    return [(4, number[each]) for each in after if each not in before] + [(3, number[each]) for each in before if each not in after]
