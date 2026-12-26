"""Events, for the people at the door.

Tickets are sold in Odoo Enterprise. What the door needs comes over here: which events are coming up, who signed up, and with which ticket.
What goes back is who arrived, and when. No email address and no phone number comes along, and a few days after an event is over, it leaves
together with its guests."""
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

KEEP = 3  # days that an event stays here after it is over
AHEAD = 60  # days before an event that it comes over
OPEN = 12  # hours before an event that the first guest can be let in


class DoorEvent(models.Model):
    _name = "door.event"
    _inherit = "bridge.guard"
    _description = "Event at the Door"
    _order = "start, id"

    name = fields.Char("Event", required=True, readonly=True)
    start = fields.Datetime(required=True, readonly=True, index=True)
    stop = fields.Datetime("End", required=True, readonly=True)
    place = fields.Char(readonly=True)
    places = fields.Integer("Room for", readonly=True, help="How many people may come. 0 stands for no limit.")
    tickets = fields.Json(readonly=True)  # what guests without one can get: [{"id": 7, "name": "Family ticket", "seats": 4, "places": 0}]
    walk_ins = fields.Boolean("Guests without a ticket", default=True, help="The door may add somebody who didn't sign up, as long as there is room.")
    guest_ids = fields.One2many("door.guest", "event_id", string="Guests", readonly=True)
    expected = fields.Integer(compute="_compute_counts")
    here = fields.Integer("Arrived", compute="_compute_counts")

    # An event with time slots is here once for each of them. Without time slots, the second number is 0.
    bridge_event = fields.Integer("Event in Enterprise", required=True, readonly=True)
    bridge_slot = fields.Integer("Time slot in Enterprise", readonly=True)

    _once = models.UniqueIndex("(bridge_event, bridge_slot)")

    @api.depends("guest_ids.state", "guest_ids.seats", "guest_ids.inside")
    def _compute_counts(self):
        good = [("event_id", "in", self.ids), ("state", "=", "good")]
        counts = {event.id: numbers for event, *numbers in self.env["door.guest"]._read_group(good, ["event_id"], ["seats:sum", "inside:sum"])}
        for event in self:
            event.expected, event.here = counts.get(event.id, (0, 0))

    # ------------------------------------------------------------ what the page at the door asks for
    @api.model
    def door_load(self, number=0):
        """The events around now, and the guests of one of them. Without a number, that is the one that is on, or that starts next.
        Only points in time are compared here, never days. So it doesn't matter which time zone the company or the user has."""
        now = fields.Datetime.now()
        events = self.search([("stop", ">", now - timedelta(hours=OPEN))])
        event = events.filtered(lambda one: one.id == number)
        if not event and events:
            on = events.filtered(lambda one: one.start <= now < one.stop)
            coming = events.filtered(lambda one: one.start > now)
            event = min(on or coming or events, key=lambda one: abs(one.start - now))
        unsent = self.env["door.guest"].search([("bridge_changed", "=", True)])
        return {
            "events": events.read(["name", "start", "stop", "place", "expected", "here"]),
            "event": event._for_door() if event else False,
            "guests": event.guest_ids._for_door(),
            "unsent": len(unsent),
            "late": any(guest.write_date < now - timedelta(seconds=30) for guest in unsent),  # normally it takes a second or two
        }

    def _for_door(self):
        left, kinds = self._left(), [{**kind, "left": self._left(kind)} for kind in self.tickets or []]
        for kind in kinds:
            kind["full"] = kind["left"] is not None and kind["left"] < kind["seats"]
        return {
            **self.read(["name", "start", "stop", "place", "expected", "here", "walk_ins"])[0],
            "open": self._is_open(),
            "over": self.stop < fields.Datetime.now(),
            "tickets": kinds,
            "left": left,
            "full": all(kind["full"] for kind in kinds) if kinds else left == 0,
        }

    def _is_open(self):
        return self.start < fields.Datetime.now() + timedelta(hours=OPEN)

    def _check_open(self):
        if not self._is_open():
            raise UserError(_("It is too early for this event. Guests can be let in from %s hours before it starts.", OPEN))

    def _left(self, kind=None):
        """How many more people may come, or None if there is no limit. With a kind of ticket, its own limit counts as well."""
        limits = [self.places - self.expected] if self.places else []
        if kind and kind["places"]:
            sold = self.guest_ids.filtered(lambda guest: guest.state == "good" and guest.bridge_ticket == kind["id"])
            limits.append(kind["places"] - sum(sold.mapped("seats")))
        return max(min(limits), 0) if limits else None

    def _tell_phones(self):
        """Every phone that has the door open looks again, so two doors see the same. Only the number travels, no names."""
        door = self.env.ref("bridge_events.group_door").sudo()
        for event in self:
            door._bus_send("bridge_events.door", {"event": event.id})

    # ------------------------------------------------------------ when it is over
    @api.autovacuum
    def _leave(self):
        """Once a day. An event whose last arrivals couldn't be sent yet stays until they are."""
        over = [("stop", "<", fields.Datetime.now() - timedelta(days=KEEP)), ("guest_ids", "not any", [("bridge_changed", "=", True)])]
        self.search(over).unlink()
