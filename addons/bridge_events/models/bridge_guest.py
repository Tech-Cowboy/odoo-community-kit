"""The way to Enterprise and back, for guests. Only one thing travels in both directions: how many people of a ticket are inside.
Everything else about a guest is only read."""
from odoo import _, api, fields, models

MANY = 20  # guests missing in Enterprise at once: more than anybody takes out by hand
STATES = {"open": "good", "done": "good", "draft": "unpaid", "cancel": "cancelled"}


class DoorGuest(models.Model):
    _inherit = "door.guest"

    @api.model
    def _there(self, domain):
        """Registrations of Enterprise, in our own words. No email address and no phone number, the door doesn't need them.

        A ticket for four is one registration with an entry limit. Whenever somebody comes in on it, Enterprise adds another registration
        that belongs to the first one, and only the last person closes the first one. Here, all of that is one guest."""
        names = ["name", "partner_id", "event_id", "event_slot_id", "event_ticket_id", "state", "barcode", "date_closed",
                 "main_registration_id", "ticket_entry_limit", "remaining_entries"]
        found = []
        for row in self.env["staff.bridge.enterprise"]._ask("event.registration", "search_read", domain=domain, fields=names):
            booked_by, ticket, seats = row["partner_id"] or [0, ""], row["event_ticket_id"] or [0, ""], max(row["ticket_entry_limit"], 1)
            name = row["name"] or booked_by[1] or _("Guest %s", row["id"])
            found.append({
                "number": row["id"],
                "main": row["main_registration_id"] and row["main_registration_id"][0],
                "event": row["event_id"][0],
                "slot": row["event_slot_id"][0] if row["event_slot_id"] else 0,
                "inside": seats if row["state"] == "done" else seats - row["remaining_entries"] if seats > 1 else 0,
                "arrived_at": row["date_closed"],
                "values": {
                    "name": name, "booked_by": "" if booked_by[1] == name else booked_by[1], "ticket": ticket[1], "bridge_ticket": ticket[0],
                    "seats": seats, "state": STATES[row["state"]], "code": row["barcode"]},
            })
        return found

    @api.model
    def _find(self, row):
        """Our record of a registration. Somebody we have just entered there ourselves is known by the ticket number."""
        return self.search([("bridge_guest", "=", row["number"])]) or self.search([("code", "=", row["values"]["code"]), ("bridge_guest", "=", 0)])

    def _news(self, row, event):
        """What is different over there. As long as something of ours is on its way, the arrival and the state are ours."""
        values = {**row["values"], "bridge_guest": row["number"]}
        if self.bridge_changed:
            del values["state"]
        elif row["inside"] != self.inside:
            values.update(inside=row["inside"], arrived_by=False, arrived_at=(row["arrived_at"] or str(fields.Datetime.now())) if row["inside"] else False)
        news = {name: value for name, value in values.items() if (value or False) != (self[name] or False)}
        return {**news, "event_id": event.id} if self.event_id != event else news

    def _gone(self):
        """Those that may leave because Enterprise doesn't have them any more. Not somebody who is inside, that stays true whatever happened
        to the ticket. And not many at once: then it is more likely that the bridge user has lost a right."""
        gone = self.filtered(lambda guest: not guest.inside)
        if len(gone) <= MANY:
            return gone
        jobs = self.env["staff.bridge.job"]
        text = _("%s guests are missing in Enterprise at once. They are kept here. Check what the bridge user may see.", len(gone))
        if not jobs.search_count([("kind", "=", "event"), ("result", "=", text)], limit=1):
            jobs.create({"direction": "in", "kind": "event", "number": gone[0].event_id.bridge_event, "contact": 0, "state": "failed", "result": text})
        return self.browse()

    # ------------------------------------------------------------ the two directions
    @api.model
    def _bridge_in(self, number):
        """Enterprise -> Community."""
        rows, guest = self._there([("id", "=", number)]), self.search([("bridge_guest", "=", number)])
        before = guest.event_id
        if not rows:
            if not guest or guest.inside:
                return _("Registration %s isn't there any more, nothing to do", number)
            guest.unlink()
            before._tell_phones()
            return _("Registration %s: removed", number)
        row = rows[0]
        if row["main"]:
            return self._bridge_in(row["main"])  # one of several people on a ticket. What counts is the ticket.
        guest = guest or self._find(row)
        event = self.env["door.event"].search([("bridge_event", "=", row["event"]), ("bridge_slot", "in", [row["slot"], 0])])
        if not event:
            guest.unlink()  # moved to an event that isn't here
            self.env["staff.bridge.job"]._add_work("in", "event", row["event"], once=True)
            return _("Registration %s: looking at its event first", number)
        news = guest._news(row, event)
        if not news:
            return _("Registration %s: no change", number)
        if guest:
            guest.write(news)
        else:
            self.create(news)
        (event | before)._tell_phones()
        return _("Registration %(number)s: %(news)s", number=number, news=", ".join(news) if guest else _("added"))

    @api.model
    def _bridge_out(self, number):
        """Community -> Enterprise: who arrived, and when. And guests who came without a ticket."""
        jobs, guest = self.env["staff.bridge.job"], self.browse(number).exists()
        if not guest.bridge_changed:
            return _("Nothing to send any more")
        # Without a number, somebody came without a ticket. If an earlier try broke off halfway, they are there already, with our ticket number.
        rows = self._there([("id", "=", guest.bridge_guest)] if guest.bridge_guest else [("barcode", "=", guest.code)])
        if rows:
            there, sent = rows[0]["number"], guest._send(rows[0])
        elif guest.bridge_guest or guest.state == "cancelled":
            there, sent = guest.bridge_guest, False
        else:
            there, sent = guest._enter(), _("entered")
        guest.write({"bridge_guest": there, "bridge_changed": False})  # last, so that nobody has to wait for Enterprise to tap this guest again
        guest.event_id._tell_phones()
        if there and not sent:  # then no webhook comes back that would tell us what else is new there
            jobs._add_work("in", "guest", there)
        return _("Registration %(number)s: %(sent)s", number=there, sent=sent or _("nothing to send"))

    def _enter(self):
        """A registration for somebody who came without a ticket. Without an email address, so Enterprise has nowhere to write to."""
        values = {
            "event_id": self.event_id.bridge_event, "event_slot_id": self.event_id.bridge_slot or False, "event_ticket_id": self.bridge_ticket or False,
            "name": self.name, "barcode": self.code, "state": "done", "date_closed": str(self.arrived_at)}
        return self.env["staff.bridge.enterprise"]._ask("event.registration", "create", vals_list=[values])[0]

    def _send(self, row):
        """Make the registration over there what this guest is here, and say what that was."""
        def ask(method, **values):
            self.env["staff.bridge.enterprise"]._ask("event.registration", method, ids=[row["number"]], **values)

        if self.state == "cancelled":  # added at the door by mistake
            if row["values"]["state"] == "cancelled":
                return False
            ask("write", vals={"state": "cancel", "date_closed": False})
            return _("cancelled")
        if self.inside == row["inside"]:
            return False
        if self.seats == 1:
            ask("write", vals={"state": "done", "date_closed": str(self.arrived_at)} if self.inside else {"state": "open", "date_closed": False})
        else:  # one person at a time, the way Enterprise's own desk does it
            for _person in range(row["inside"], self.inside):
                ask("action_attend_event")
            for inside in range(row["inside"], self.inside, -1):
                ask("action_confirm_and_reset" if inside == self.seats else "action_cancel_last_sub_registration")
        return _("%(inside)s of %(seats)s arrived", inside=self.inside, seats=self.seats)
