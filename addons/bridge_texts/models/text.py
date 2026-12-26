"""Text messages to staff.

Enterprise has the SMS service, the number and the STOP list. It gets a phone number and the words from here, nothing else, and tells us
what became of them. Whoever wants to tell somebody something calls _tell."""
import secrets
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo import api, fields, models

from .words import LONGEST, plain

LATE = timedelta(hours=6)  # a text that could not go out for that long is old news
FOLLOW = timedelta(days=3)  # for how long the comparison asks what became of a text
STOPPED = "Their number is on the STOP list in Enterprise."
CANT = "This number can't get texts. Ask them to check it under My texts."
# What Enterprise calls it when a text did not go out, and what to do about it
WHY = {
    "sms_credit": "No credit left for texts in Enterprise.",
    "sms_acc": "The SMS service in Enterprise isn't set up yet.",
    "sms_registration_needed": "The business number isn't registered for this country yet.",
    "sms_database_non_active": "The Enterprise database isn't activated.",
    "sms_server": "The SMS service did not answer Enterprise.",
    "sms_number_missing": CANT,
    "sms_number_format": CANT,
    "sms_country_not_supported": "The SMS service doesn't send to this country.",
    "sms_blacklist": STOPPED,
    "sms_optout": STOPPED,
}
STATES = {"outgoing": "handed", "process": "handed", "pending": "sent", "sent": "delivered"}  # theirs: ours


class StaffText(models.Model):
    _name = "staff.text"
    _inherit = "bridge.guard"
    _description = "Text Message"
    _order = "id desc"
    _rec_name = "body"

    employee_id = fields.Many2one("hr.employee", "To", required=True, index=True, ondelete="cascade")
    number = fields.Char()
    body = fields.Text("Message", required=True)
    urgent = fields.Boolean("Can't wait")
    start = fields.Datetime("It is about something at")
    at = fields.Datetime("Goes out", required=True)
    until = fields.Datetime("Too late after", required=True)
    state = fields.Selection([
        ("waiting", "Waiting"), ("handed", "In Enterprise"), ("sent", "Sent"), ("delivered", "Delivered"), ("practice", "Practice"),
        ("failed", "Did not go out"), ("dropped", "Not sent"),
    ], default="waiting", required=True, index=True)
    why = fields.Char("What happened")
    practice = fields.Boolean()
    # The text's own number over there. If an answer gets lost, we find the text by it and don't send it twice.
    key = fields.Char(required=True, copy=False, default=lambda self: secrets.token_hex(16))
    bridge_sms = fields.Integer("Text in Enterprise", copy=False, index=True)

    # ------------------------------------------------------------ for other modules
    @api.model
    def _tell(self, employees, words, start=None, urgent=False):
        """Text these employees. Who has not said yes gets nothing, and the list says so.
        start: when the thing is that it is about. No text goes out after that. urgent: don't wait for the morning."""
        people, body = employees.sudo(), self._body(words)
        at, until = self._times(start, urgent)
        texts = self.sudo().create([{
            "employee_id": person.id, "number": person.text_number, "body": body, "urgent": urgent, "start": start, "at": at, "until": until,
            "practice": not self._live(),  # decided now: somebody may switch on real texts while this one waits for the morning
        } for person in people])
        for text in texts:
            if not text.number:
                text._end("dropped", "Has not said yes to texts.")
            elif start and start <= fields.Datetime.now():
                text._end("dropped", "It was about something that has already started.")
            else:
                text._queue()
        return texts

    @api.model
    def _body(self, words, cut=True):
        """The name of the company in front, so that people know who it is. Too long gets cut, unless somebody can still change it."""
        words = plain(f"{self.env.company.name}: {words or ''}")
        return words if len(words) <= LONGEST or not cut else words[:LONGEST - 3].rstrip(" ,.") + "..."

    @api.model
    def _live(self):
        return self.env["ir.config_parameter"].sudo().get_bool("bridge_texts.live")

    # ------------------------------------------------------------ when
    @api.model
    def _hours(self):
        """From when to when texts may go out."""
        settings = self.env["ir.config_parameter"].sudo()
        return settings.get_int("bridge_texts.from", 8), settings.get_int("bridge_texts.to", 20)

    @api.model
    def _zone(self):
        """A new Odoo company is on UTC, whatever its address. Then the time zone of the user is the better guess."""
        zone = self.env.company.tz
        if not zone or zone == "UTC":
            zone = self.env.user.tz or self.env.ref("base.user_admin").sudo().tz
        return ZoneInfo(zone or "UTC")

    @api.model
    def _clock(self, when):
        """Tue, Jan 5, 8:00 AM"""
        there = when.replace(tzinfo=UTC).astimezone(self._zone())
        return f"{there:%a, %b} {there.day}, {there.hour % 12 or 12}:{there:%M %p}"

    @api.model
    def _daytime(self, now):
        """Now, or the morning if it is too early or too late for a text."""
        (first, last), zone = self._hours(), self._zone()
        there = now.replace(tzinfo=UTC).astimezone(zone)
        if first <= there.hour < last:
            return now
        day = there.date() + timedelta(days=there.hour >= last)
        return datetime.combine(day, time(first), zone).astimezone(UTC).replace(tzinfo=None)

    @api.model
    def _times(self, start, urgent):
        """When it goes out, and when it is too late."""
        now = fields.Datetime.now()
        at = now if urgent else self._daytime(now)
        if start and start <= at:  # in the morning it would be too late
            at = now
        return at, min(at + LATE, start or at + LATE)

    def _queue(self):
        """A job of the bridge, for when the time has come."""
        for text in self:
            if text.at > fields.Datetime.now():
                text.why = f"Quiet hours. It goes out {self._clock(text.at)}."
            self.env["staff.bridge.job"].sudo().create({"direction": "out", "kind": "text", "number": text.id, "contact": 0, "next_try": text.at})
            self.env.ref("staff_bridge.cron_queue").sudo()._trigger(text.at)

    def _end(self, state, why=False):
        self.write({"state": state, "why": why})
        return f"{dict(self._fields['state'].selection)[state]}. {why or ''}".strip()

    def action_cancel(self):
        self.check_access("write")
        self.filtered(lambda text: text.state == "waiting")._end("dropped", f"Taken back by {self.env.user.name}.")

    def action_open_there(self):
        """Practice texts are not in the list over there, because they are marked. Their own page can be opened."""
        self.check_access("read")
        address = self.env["staff.bridge.enterprise"]._setting("url").rstrip("/")
        return {"type": "ir.actions.act_url", "url": f"{address}/odoo/sms.sms/{self.bridge_sms}", "target": "new"}

    # ------------------------------------------------------------ the two directions
    @api.model
    def _bridge_out(self, number):
        """Community -> Enterprise: the phone number and the words."""
        there, text, now = self.env["staff.bridge.enterprise"], self.browse(number).exists(), fields.Datetime.now()
        if text.state != "waiting":
            return "Nothing to do"
        person = text.employee_id
        if not person.active or person.text_number != text.number:
            return text._end("dropped", "They don't want texts at this number any more.")
        if now >= text.until:
            return text._end("failed", "It could not go out in time.")
        at, until = self._times(text.start, text.urgent)
        if at > now:  # Enterprise was away for a while, and now it is night
            text.write({"at": at, "until": until})
            text._queue()
            return "Waits for the morning"
        known = there._ask("sms.sms", "search", domain=[("uuid", "=", text.key)], limit=1)
        if not known:
            if there._ask("phone.blacklist", "search", domain=[("number", "=", text.number)], limit=1):
                person._texts_off(STOPPED)
                return text._end("dropped", STOPPED)
            values = {"number": text.number, "body": text.body, "uuid": text.key, "sms_type": "alert"}
            text.practice = text.practice or not self._live()  # or somebody has switched real texts off since
            if text.practice:  # The queue over there takes neither cancelled texts nor marked ones, so nothing can go out
                values.update({"state": "canceled", "to_delete": True})
            known = there._ask("sms.sms", "create", vals_list=[values])
        text.bridge_sms = known[0]
        if text.practice:
            return text._end("practice", "Cancelled in Enterprise, so nobody got it.")
        return text._end("handed")

    @api.model
    def _bridge_in(self, sms):
        """Enterprise -> Community: what became of it."""
        text = self.search([("bridge_sms", "=", sms)], limit=1)
        if not text:
            return "Not one of ours"
        rows = self.env["staff.bridge.enterprise"]._ask("sms.sms", "search_read", domain=[("id", "=", sms)], fields=["state", "failure_type"])
        if not rows:  # Odoo clears delivered texts away, but somebody may have deleted it as well
            return text._end(text.state, "It is no longer in Enterprise.")
        state, why = text._news(rows[0])
        if (state, why) == (text.state, text.why):
            return "No change"
        return text._end(state, why)

    def _news(self, row):
        """Their words in ours."""
        if row["state"] == "canceled":
            return ("practice", self.why) if self.practice else ("dropped", "Somebody cancelled it in Enterprise.")
        if row["state"] == "error":
            return "failed", WHY.get(row["failure_type"]) or f"Enterprise did not send it ({row['failure_type'] or 'no reason given'})."
        return STATES.get(row["state"], "handed"), False

    @api.model
    def _bridge_stop(self, number):
        """Somebody was put on the STOP list in Enterprise: that counts here as well."""
        rows = self.env["staff.bridge.enterprise"]._ask("phone.blacklist", "search_read", domain=[("id", "=", number)], fields=["number"])
        people = self.env["hr.employee"].search([("text_number", "in", [row["number"] for row in rows])])
        people._texts_off(STOPPED)
        return "No more texts to " + ", ".join(people.mapped("name")) if people else "Nobody here has that number"

    # ------------------------------------------------------------ the safety net
    @api.model
    def _bridge_compare(self):
        """What happened to our texts, and who is on the STOP list? Queue whatever is news."""
        there, jobs, count = self.env["staff.bridge.enterprise"], self.env["staff.bridge.job"], 0
        texts = self.search([("bridge_sms", ">", 0), ("state", "in", ("handed", "sent", "practice")), ("at", ">", fields.Datetime.now() - FOLLOW)])
        rows = {row["id"]: row for row in there._ask("sms.sms", "search_read", domain=[("id", "in", texts.mapped("bridge_sms"))], fields=["state", "failure_type"])} if texts else {}
        for text in texts:
            row = rows.get(text.bridge_sms)
            if row and text._news(row) != (text.state, text.why):
                jobs._add_work("in", "text", text.bridge_sms, once=True)
                count += 1
        numbers = self.env["hr.employee"].search([("text_number", "!=", False)]).mapped("text_number")
        for stop in there._ask("phone.blacklist", "search", domain=[("number", "in", numbers)]) if numbers else []:
            jobs._add_work("in", "text_stop", stop, once=True)
            count += 1
        return count

    @api.autovacuum
    def _gc_texts(self):
        self.search([("create_date", "<", fields.Datetime.now() - timedelta(days=90))]).unlink()
