"""Guests, and what happens to them at the door."""
import secrets

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class DoorGuest(models.Model):
    _name = "door.guest"
    _inherit = "bridge.guard"
    _description = "Guest"
    _order = "name, id"

    name = fields.Char(required=True, readonly=True)
    event_id = fields.Many2one("door.event", required=True, readonly=True, index=True, ondelete="cascade")
    ticket = fields.Char(readonly=True)
    booked_by = fields.Char(readonly=True)
    state = fields.Selection(
        [("good", "Good"), ("unpaid", "Not paid yet"), ("cancelled", "Cancelled")], "Ticket is", default="good", required=True, readonly=True)
    seats = fields.Integer("Lets in", default=1, required=True, readonly=True, help="A family ticket can be for four. In Enterprise, that is its entry limit.")
    inside = fields.Integer("Arrived", readonly=True, help="How many of them are here")
    arrived_at = fields.Datetime(readonly=True)
    arrived_by = fields.Many2one("res.users", "Let in by", readonly=True)
    walk_in = fields.Boolean("Came without a ticket", readonly=True)

    code = fields.Char("Ticket number", readonly=True, index=True, groups="bridge_events.group_door_manager")  # what the QR code says
    bridge_guest = fields.Integer("Registration in Enterprise", readonly=True)
    bridge_ticket = fields.Integer("Kind of ticket in Enterprise", readonly=True)
    # Changed here, and Enterprise doesn't know yet. Somebody may tap Arrived and take it back while the first of the two is still on its way.
    # Compared with what both sides last agreed on, that would look like no change at all, so there is a mark instead.
    bridge_changed = fields.Boolean("Not in Enterprise yet", readonly=True)

    _guest_once = models.UniqueIndex("(bridge_guest) WHERE bridge_guest > 0")
    _code_once = models.UniqueIndex("(code) WHERE code IS NOT NULL")

    def _for_door(self):
        return self.read(["name", "ticket", "booked_by", "state", "seats", "inside", "arrived_at", "arrived_by", "walk_in"])

    # ------------------------------------------------------------ somebody is at the door
    @api.model
    def door_scan(self, code, event):
        """A ticket in front of the camera. If everything is fine, the guest is let in right away. Otherwise the answer says why not."""
        self.check_access("read")
        guest = self.sudo().search([("code", "=", code.strip())]).sudo(False)._filtered_access("read").sudo()  # helpers can't search by the number
        if not guest:
            return {"answer": "unknown"}
        if guest.state != "good":
            answer = guest.state
        elif guest.inside >= guest.seats:
            answer = "already"
        elif guest.event_id.id != event:
            answer = "other"
        elif guest.seats - guest.inside > 1:
            answer = "how_many"
        else:
            return guest.door_let_in()
        theirs = guest.event_id
        return {"answer": answer, "guest": guest._for_door()[0], "event": {**theirs.read(["name", "start", "stop"])[0], "open": theirs._is_open()}}

    def door_let_in(self, count=1):
        """If two doors let in the same guest at the same moment, the database stops the slower one. Odoo then runs this again for it, and
        finds that the guest is already inside."""
        self.ensure_one()
        self.check_access("read")
        guest = self.sudo()
        if guest.state != "good":
            raise UserError(_("%s can't be let in with this ticket.", guest.name))
        guest.event_id._check_open()
        left = guest.seats - guest.inside
        if left < 1:
            return {"answer": "already", "guest": guest._for_door()[0]}
        if not 1 <= count <= left:
            raise UserError(_("This ticket is good for %s more.", left))
        guest._change({"inside": guest.inside + count, "arrived_at": fields.Datetime.now(), "arrived_by": self.env.uid})
        return {"answer": "good", "guest": guest._for_door()[0], "count": count}

    def door_take_back(self, count=0):
        """It was the wrong one. Without a count, everybody on this ticket is out again."""
        self.ensure_one()
        self.check_access("read")
        guest = self.sudo()
        inside = guest.inside - count if 0 < count < guest.inside else 0
        values = {"inside": inside} if inside else {"inside": 0, "arrived_at": False, "arrived_by": False}
        if guest.walk_in and not inside:
            values["state"] = "cancelled"  # only came because of that tap, so nobody is expected any more
        guest._change(values)

    @api.model
    def door_add(self, event, name, ticket=0):
        """Somebody without a ticket. They get a ticket number from here, and with it Enterprise can tell when we send them a second time."""
        event = self.env["door.event"].browse(event)
        event.check_access("read")
        event._check_open()
        kind = next((kind for kind in event.tickets or [] if kind["id"] == ticket), None)
        seats, left = kind["seats"] if kind else 1, event._left(kind)
        if not event.walk_ins:
            raise UserError(_("This event is only for guests with a ticket."))
        if not name.strip():
            raise UserError(_("Please enter a name."))
        if event.tickets and not kind:
            raise UserError(_("Please choose a ticket."))
        if left is not None:
            if left < seats:
                raise UserError(_("There is no room left."))
            event.sudo().write({})  # two doors, and one place left: both touch the event, so the database stops the slower one, as in door_let_in
        guest = self.sudo().create({
            "name": name.strip(), "event_id": event.id, "ticket": kind and kind["name"], "bridge_ticket": kind and kind["id"],
            "seats": seats, "walk_in": True, "code": str(secrets.randbits(64))})
        guest._change({"inside": seats, "arrived_at": fields.Datetime.now(), "arrived_by": self.env.uid})
        return guest._for_door()[0]

    def _change(self, values):
        """Something happened at the door. Telling Enterprise is a job in the queue, so nobody here waits for it."""
        self.write({**values, "bridge_changed": True})
        self.env["staff.bridge.job"]._add_work("out", "guest", self.id)
        self.event_id._tell_phones()
