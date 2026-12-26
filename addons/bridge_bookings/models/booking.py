"""Bookings, checked in by the staff.

Customers book in Enterprise. The booking shows up here, and whoever is there marks it: arrived, or no-show. Only that one word goes back.
Who looks after a booking stays here. Over there, nobody from the staff becomes organizer, attendee or resource of it."""
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo import api, fields, models
from odoo.exceptions import UserError

MARKS = ("booked", "attended", "no_show")  # what may be changed here. Cancelling can mean a refund or an email, so that is done over there.
CAME = ("attended", "no_show")  # what staff say about somebody
BEHIND, AHEAD = 2, 60  # days that the comparison looks back and ahead
KEEP = 90  # days that a booking stays here after it is over
MANY = 20  # bookings missing at once: more than anybody takes out by hand


class StaffBooking(models.Model):
    _name = "staff.booking"
    _inherit = "bridge.guard"
    _description = "Booking"
    _order = "start, id"

    # From Enterprise
    name = fields.Char("Customer", readonly=True)
    type_id = fields.Many2one("staff.booking.type", "What", readonly=True, required=True, ondelete="cascade")
    start = fields.Datetime(readonly=True, required=True, index=True)
    stop = fields.Datetime("End", readonly=True, required=True)
    seats = fields.Integer("People", readonly=True)
    place = fields.Char(readonly=True)
    phone = fields.Char(readonly=True)
    email = fields.Char(readonly=True)
    answers = fields.Text(readonly=True)

    # Both ways
    status = fields.Selection([("request", "Not confirmed yet"), ("booked", "Expected"), ("attended", "Arrived"), ("no_show", "No-show"), ("cancelled", "Cancelled")],
                              default="booked", required=True, readonly=True)

    # Stays here. Without the bypass, a booking would look to staff as if nobody had it: only HR may read employee records.
    employee_ids = fields.Many2many("hr.employee", string="Looked after by", bypass_search_access=True)
    note = fields.Text("Staff note")
    marked_by_id = fields.Many2one("res.users", "Marked by", readonly=True)
    marked_at = fields.Datetime(readonly=True)
    unmarked = fields.Char(readonly=True, copy=False)  # the status before somebody marked it, for "Undo"

    can_mark = fields.Boolean(compute="_compute_can_mark")
    color = fields.Integer(related="type_id.id", string="Color")

    bridge_event = fields.Integer("Number in Enterprise", readonly=True, copy=False)
    bridge_status = fields.Char(readonly=True, copy=False)  # what both sides last agreed on

    _event_once = models.UniqueIndex("(bridge_event) WHERE bridge_event > 0")

    @api.depends("name", "type_id.name")
    def _compute_display_name(self):
        for booking in self:
            booking.display_name = ", ".join(filter(None, [booking.name, booking.type_id.name]))

    @api.depends("start", "status")
    @api.depends_context("tz")
    def _compute_can_mark(self):
        end = self._end_of_today()
        for booking in self:
            booking.can_mark = bool(booking.start) and booking.start < end and booking.status != "cancelled"

    @api.model
    def _end_of_today(self):
        """Midnight on the clock of whoever looks, not of the server: a new company is on UTC."""
        zone = ZoneInfo(self.env.context.get("tz") or self.env.user.tz or self.env.company.partner_id.tz or "UTC")
        day = datetime.now(zone).date() + timedelta(days=1)
        return datetime.combine(day, time(), zone).astimezone(UTC).replace(tzinfo=None)

    # ------------------------------------------------------------ check-in
    def action_arrived(self):
        self._mark("attended")

    def action_no_show(self):
        self._mark("no_show")

    def action_undo(self):
        """Back to what it was. Not every booking was confirmed before the customer came."""
        self._mark(None)

    def _mark(self, status):
        self.check_access("read")  # everybody on staff who sees the booking
        if not all(self.mapped("can_mark")):
            raise UserError("This booking can't be marked. It is cancelled, or it is not today yet.")
        for booking in self.sudo():
            before = booking.unmarked or "booked" if booking.status in CAME else booking.status
            booking.write({"status": status or before, "unmarked": status and before, "marked_by_id": status and self.env.uid, "marked_at": status and fields.Datetime.now()})

    def write(self, vals):
        result = super().write(vals)
        if "status" in vals and not self.env.context.get("from_bridge"):
            for booking in self.filtered("bridge_event"):
                self.env["staff.bridge.job"].sudo()._add_work("out", "booking", booking.id)
        return result

    # ------------------------------------------------------------ how a booking looks over there
    @api.model
    def _events(self, domain):
        """Bookings of Enterprise, in our own words. {number: booking, or None if it is not for us}"""
        there, kinds = self.env["staff.bridge.enterprise"], {kind.bridge_type: kind for kind in self.env["staff.booking.type"].search([("show", "=", True)])}
        names = ["name", "active", "start", "stop", "location", "effective_privacy", "appointment_type_id", "appointment_status", "appointment_booker_id",
                 "appointment_resource_ids", "total_capacity_reserved"]
        rows = there._ask("calendar.event", "search_read", domain=domain, fields=names, context={"active_test": False})
        kind = lambda row: kinds.get(row["appointment_type_id"] and row["appointment_type_id"][0])
        # A private one only says "Busy" to the bridge user, and can't be marked. An archived one that isn't cancelled was put away.
        ours = [row for row in rows if kind(row) and row["effective_privacy"] != "private" and (row["active"] or row["appointment_status"] == "cancelled")]

        def ask(model, numbers, names, field="id"):
            return there._ask(model, "search_read", domain=[(field, "in", sorted(numbers))], fields=names) if numbers else []

        # What isn't ticked isn't even asked for.
        booker = lambda row: row["appointment_booker_id"] and row["appointment_booker_id"][0]
        people = {one["id"]: one for one in ask("res.partner", {booker(row) for row in ours if kind(row).with_contact and booker(row)}, ["phone", "email"])}
        places = {one["id"]: one["name"] for one in ask("appointment.resource", {number for row in ours for number in row["appointment_resource_ids"]}, ["name"])}
        answers = {}
        for one in ask("appointment.answer.input", {row["id"] for row in ours if kind(row).with_answers}, ["calendar_event_id", "question_id", "question_type", "value_answer_id", "value_text_box"], "calendar_event_id"):
            answer = one["value_answer_id"][1] if one["value_answer_id"] else one["value_text_box"]
            if answer and one["question_type"] != "phone":  # a phone number is contact details, and has its own tick
                answers.setdefault(one["calendar_event_id"][0], {}).setdefault(one["question_id"][1], []).append(answer)

        found = dict.fromkeys((row["id"] for row in rows))
        for row in ours:
            person = people.get(booker(row), {})
            found[row["id"]] = {
                "status": row["appointment_status"] or "booked",
                "values": {
                    "name": row["appointment_booker_id"][1] if booker(row) else row["name"],
                    "type_id": kind(row).id,
                    "start": row["start"],
                    "stop": row["stop"],
                    "seats": row["total_capacity_reserved"] or 1,
                    "place": ", ".join(filter(None, [row["location"], *(places.get(number) for number in row["appointment_resource_ids"])])) or False,
                    "phone": person.get("phone") or False,
                    "email": person.get("email") or False,
                    "answers": "\n".join(f"{question} {', '.join(said)}" for question, said in answers.get(row["id"], {}).items()) or False,
                },
            }
        return found

    def _ours(self):
        return {"name": self.name, "type_id": self.type_id.id, "start": str(self.start), "stop": str(self.stop), "seats": self.seats,
                **{name: self[name] or False for name in ("place", "phone", "email", "answers")}}

    # ------------------------------------------------------------ the two directions
    @api.model
    def _bridge_in(self, event):
        """Enterprise -> Community. The webhook comes for every meeting of the company, most are not for us."""
        theirs, booking = self._events([("id", "=", event)]).get(event), self.search([("bridge_event", "=", event)])
        if not theirs:
            if not booking:
                return "Not a booking for the staff. Nothing to do"
            gone = booking.display_name
            booking.unlink()
            return f"{gone}. Removed"
        status = theirs["status"]
        if not booking:
            if status == "cancelled" or theirs["values"]["stop"] < str(fields.Datetime.now() - timedelta(days=BEHIND)):
                return "Cancelled or over, stays there"
            booking = self.create({**theirs["values"], "status": status, "bridge_event": event, "bridge_status": status})
            return f"{booking.display_name}. Added"
        ours = booking._ours()
        news = {name: value for name, value in theirs["values"].items() if value != ours[name]}
        # Marked on both sides before they talked: ours wins. Whoever marked it here saw the customer. But cancelled is cancelled.
        if status != booking.status and (status == "cancelled" or booking.status == booking.bridge_status):
            news.update(status=status, marked_by_id=False, marked_at=False)
        if status in ("cancelled", news.get("status"), booking.status):
            news["bridge_status"] = status
        booking.write(news)
        return f"{booking.display_name}. " + (", ".join(name for name in news if name in ours or name == "status") or "No change")

    @api.model
    def _bridge_out(self, number):
        """Community -> Enterprise. One word, and nothing else."""
        booking = self.browse(number).exists()
        if not booking:
            return "Removed in the meantime"
        # Look first: marking a cancelled booking over there would bring it back to life.
        theirs = self._events([("id", "=", booking.bridge_event)]).get(booking.bridge_event)
        if not theirs or theirs["status"] == "cancelled":
            self.env["staff.bridge.job"]._add_work("in", "booking", booking.bridge_event)
            return f"{booking.display_name}. Changed there, looking again"
        # "Not confirmed yet" only goes there to take our own mark back. Somebody there may have confirmed it in the meantime.
        send = booking.status != theirs["status"] and (booking.status in MARKS or booking.status == "request" and theirs["status"] in CAME)
        if send:
            self.env["staff.bridge.enterprise"]._ask("calendar.event", "write", ids=[booking.bridge_event], vals={"appointment_status": booking.status})
        booking.bridge_status = booking.status
        return f"{booking.display_name}. " + (f"{dict(self._fields['status'].selection)[booking.status]}, sent" if send else "No change")

    # ------------------------------------------------------------ the safety net
    @api.model
    def _bridge_compare(self):
        """Read the bookings of both sides, and queue whatever is different."""
        jobs, now = self.env["staff.bridge.job"], fields.Datetime.now()
        since, until = str(now - timedelta(days=BEHIND)), str(now + timedelta(days=AHEAD))
        kinds = self.env["staff.booking.type"].search([("show", "=", True)]).mapped("bridge_type")
        there = self._events([("appointment_type_id", "in", kinds), ("stop", ">=", since), ("start", "<=", until)]) if kinds else {}
        there = {event: row for event, row in there.items() if row}
        here = {booking.bridge_event: booking for booking in self.search([("bridge_event", ">", 0), "|", ("bridge_event", "in", list(there)), "&", ("stop", ">=", since), ("start", "<=", until)])}
        missing = here.keys() - there.keys()
        if len(missing) > MANY:
            text = f"{len(missing)} bookings are missing in Enterprise at once. They are kept here. Check what the bridge user may see."
            if not jobs.search_count([("kind", "=", "booking"), ("result", "=", text)], limit=1):
                jobs.create({"direction": "in", "kind": "booking", "number": 0, "contact": 0, "state": "failed", "result": text})
            missing = set()
        out = {event for event, booking in here.items() if event in there and booking.status != there[event]["status"] != "cancelled" and booking.status != booking.bridge_status}
        into = missing | {event for event, row in there.items() if (
            row["values"] != here[event]._ours() or row["status"] != here[event].status and event not in out if event in here else row["status"] != "cancelled")}
        for event in into:
            jobs._add_work("in", "booking", event, once=True)
        for event in out:
            jobs._add_work("out", "booking", here[event].id, once=True)
        return len(into) + len(out)

    @api.autovacuum
    def _gc_old(self):
        """Names and phone numbers of customers are not kept here for ever. Enterprise still has the booking."""
        self.with_context(from_bridge=True).search([("stop", "<", fields.Datetime.now() - timedelta(days=KEEP))]).unlink()
