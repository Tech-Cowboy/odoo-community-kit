"""The tablets at the wall. A tablet hangs at a workplace, so whoever uses it is at work, and nobody is asked where they are.

That only works if the page can't be opened anywhere else. So the address alone is worth nothing: a manager sets the tablet up once, and it
keeps a key of its own in a cookie. Odoo only knows the fingerprint of that key."""
import hashlib
import secrets
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.orm.models import NO_ACCESS


class ClockTablet(models.Model):
    _name = "clock.tablet"
    _description = "Tablet at the wall"
    _order = "name, id"

    name = fields.Char("Tablet", required=True)
    place_id = fields.Many2one("clock.place", "Workplace", required=True, ondelete="restrict", default=lambda self: self.env.company.clock_place_ids[:1])
    company_id = fields.Many2one(related="place_id.company_id", store=True)
    active = fields.Boolean(default=True)
    key = fields.Char(groups=NO_ACCESS, copy=False, index=True)
    seen = fields.Datetime("Last seen", readonly=True, copy=False)
    ready = fields.Boolean(compute="_compute_status")
    status = fields.Char(compute="_compute_status")
    wrong_ids = fields.One2many("clock.tablet.wrong", "tablet_id", readonly=True)

    @api.depends("key", "seen", "place_id.active")
    def _compute_status(self):
        for tablet in self:
            tablet.ready = bool(tablet.sudo().key)
            fresh = tablet.seen and tablet.seen > fields.Datetime.now() - timedelta(minutes=15)
            tablet.status = (_("Its workplace is archived") if tablet.place_id and not tablet.place_id.active else
                             _("Not set up yet") if not tablet.ready else _("Works") if fresh else _("Switched off, or no internet"))

    def write(self, vals):
        """At a workplace of another company, a tablet would show the names of their people. So after a change it still has to be one of ours."""
        done = super().write(vals)
        self.check_access("write")
        return done

    @api.model
    def _fingerprint(self, key):
        return hashlib.sha256(key.encode()).hexdigest()

    @api.model
    def _by_key(self, key):
        """Whose key this is. Nobody's, if the tablet or its workplace is archived."""
        return self.sudo().search([("key", "=", self._fingerprint(key)), ("place_id.active", "=", True)], limit=1) if key else self.sudo().browse()

    def _new_key(self):
        """From now on, only whoever has this key is this tablet."""
        key = secrets.token_urlsafe(32)
        self.sudo().write({"key": self._fingerprint(key), "seen": fields.Datetime.now()})
        return key

    def action_use_this_device(self):
        """Pressed on the tablet itself. The page it opens logs the manager out and shows the names."""
        self.ensure_one()
        self.check_access("write")
        if not self.place_id.active:
            raise UserError(_("The workplace of this tablet is archived. Choose another one first."))
        return {"type": "ir.actions.act_url", "target": "self", "url": f"/clock/tablet/start?key={self._new_key()}"}

    def action_forget(self):
        """Lost, stolen, or replaced: the key of that tablet is worth nothing any more."""
        self.check_access("write")
        self.sudo().write({"key": False, "seen": False})
