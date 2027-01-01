"""Notes, both ways. A note there hangs at the contact, a note here at the lead.

They travel as plain text, because nobody's text should become a page in the other program. Who wrote it and when goes along. A note that is
deleted on one side stays on the other. Emails and texts to customers don't travel at all."""
from datetime import timedelta

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.tools import html2plaintext, plaintext2html

from .api import HighLevelError
from .values import moment, plain


class Lead(models.Model):
    _inherit = "crm.lead"

    def _message_post_after_hook(self, message):
        result = super()._message_post_after_hook(message)
        if message._highlevel_note() and self._highlevel_travels(paused=True):  # no look finds a note later, as it does with a step
            self.env["highlevel.trip"].sudo()._add("note", message, lead=self)
        return result

    @api.model
    def _highlevel_for(self, contact):
        """The lead for what hangs at a contact: an open one before a closed one, and the newest of them. One that GoHighLevel refused knows its
        contact too, but nothing that hangs there belongs to it."""
        leads = self.search([("highlevel_contact", "=", contact), ("highlevel_id", "!=", False), ("highlevel_gone", "=", False)], order="id desc")
        return leads.filtered(lambda lead: lead._highlevel_status() == "open")[:1] or leads[:1]


class Message(models.Model):
    _inherit = "mail.message"

    def write(self, vals):
        result = super().write(vals)
        if "body" in vals and not self.env.context.get("highlevel_quiet") and "crm.lead" in self.mapped("model"):
            for message in self.filtered(lambda message: message._highlevel_note()):
                if lead := self.env["crm.lead"].browse(message.res_id).exists()._highlevel_travels(paused=True):
                    self.env["highlevel.trip"].sudo()._add("note", message, lead=lead)
        return result

    def _highlevel_note(self):
        """A note that somebody wrote at a lead. Not a message to the customer, and not what Odoo writes by itself."""
        message = self.sudo()
        return message.model == "crm.lead" and message.message_type == "comment" and message.subtype_id == self.env.ref("mail.mt_note") \
            and not self.env.context.get("highlevel_quiet")

    def _highlevel_text(self):
        files = self.attachment_ids.mapped("name")
        text = html2plaintext(self.body or "", include_references=False).strip()
        return "\n".join(part for part in (text, _("Files in Odoo: %s", ", ".join(files)) if files else "") if part)


class Account(models.Model):
    _inherit = "highlevel.account"

    # ------------------------------------------------------------ here -> there
    def _note_out(self, trip, api, again):
        message = self.env["mail.message"].browse(trip.number).exists()
        lead = self.env["crm.lead"].browse(message.res_id if message.model == "crm.lead" else 0).exists()
        text = message._highlevel_text() if lead else ""
        if not text or not lead._highlevel_travels():
            return _("Not needed any more")
        self._contact_there(lead, api)
        twin = self.env["highlevel.twin"]._of("note", message.ids)
        person = self._person_of(message.author_id.main_user_id)
        there = text if person else _("%(who)s wrote in Odoo: %(text)s", who=message.author_id.name or message.email_from or _("Somebody"), text=text)
        if twin:
            if plain("text", text) == plain("text", (twin.agreed or {}).get("text", ["", ""])[1]):
                return ""
            row = api.call("PATCH", f"/notes/{twin.code}", {"body": self._as_note(there)})
        else:
            row = self._note_again(lead, there, api) if again else None
            about = [{"objectKey": "contact", "recordId": lead.highlevel_contact}, {"objectKey": "opportunity", "recordId": lead.highlevel_id}]
            row = row or api.call("POST", "/notes/", {"body": self._as_note(there), "relations": about, **({"userId": person} if person else {})})
            twin = twin.create({"kind": "note", "number": message.id, "code": row["id"], "contact": lead.highlevel_contact})
        twin.agreed = {"text": [self._text_of(row), text]}
        return _("Note: %s", text[:80])

    def _contact_there(self, lead, api):
        """Notes and follow-ups hang at the contact. If the lead isn't there yet, it goes first."""
        if not lead.highlevel_id or lead.highlevel_gone:
            try:
                lead._highlevel_send_new(self, api, again=True)
            except HighLevelError as error:
                if error.kind != "no" or not lead.highlevel_id:
                    raise  # else only something about the contact was refused, and the lead's own trip says so
        if not lead.highlevel_contact:
            raise HighLevelError(_("GoHighLevel has no contact for this lead, so there is no place for it."))

    @api.model
    def _as_note(self, text):
        """HighLevel takes plain text or HTML, and decides by looking at it. So a text with such signs goes as proper HTML."""
        return str(plaintext2html(text)) if set(text) & set("<>&") else text

    @api.model
    def _text_of(self, row):
        text = row.get("bodyText") or html2plaintext(row.get("body") or "", include_references=False)
        return "\n".join(part for part in ((row.get("title") or "").strip(), text.strip()) if part)

    def _note_again(self, lead, text, api):
        """The last try broke off. If the note did arrive, it is there without one here."""
        known = set(self.env["highlevel.twin"].search([("kind", "=", "note"), ("contact", "=", lead.highlevel_contact)]).mapped("code"))
        rows = (row for row in api.notes([lead.highlevel_contact]) if row["id"] not in known)
        return next((row for row in rows if plain("text", self._text_of(row)) == plain("text", text)), None)

    # ------------------------------------------------------------ there -> here
    def _notes_in(self, api):
        """What was written there since the last look, and everything for leads that are new here."""
        since = self.notes_since
        begin = (fields.Datetime.now() - timedelta(minutes=10)).isoformat() + ".000Z"  # a little too far back is harmless
        leads = self.env["crm.lead"].search([("highlevel_contact", "!=", False), ("highlevel_id", "!=", False), ("highlevel_gone", "=", False)])
        new, old = leads.filtered(lambda lead: not lead.highlevel_heard), leads.filtered("highlevel_heard")
        for place in range(0, len(new), 200):
            some = new[place:place + 200]
            quiet = self.with_context(**self._brings())  # they are as old as their leads
            for row in sorted(api.notes(sorted(set(some.mapped("highlevel_contact")))), key=lambda row: row["dateAdded"]):
                quiet._note_in(row, first=True)
            some.with_env(quiet.env).highlevel_heard = True
            quiet.env.flush_all()
            self._breathe()
        for row in sorted(api.notes(sorted(set(old.mapped("highlevel_contact"))), since), key=lambda row: row["dateAdded"]):
            self._note_in(row)
        self.notes_since = begin
        self._save()

    def _note_in(self, row, first=False):
        about = {one.get("objectKey"): one.get("recordId") for one in row.get("relations") or []}
        lead = self.env["crm.lead"]
        if about.get("opportunity"):  # it belongs to one opportunity. If that one isn't here, neither is its note
            lead = lead.search([("highlevel_id", "=", about["opportunity"]), ("highlevel_gone", "=", False)])
        elif about.get("contact"):
            lead = lead._highlevel_for(about["contact"])
        text, twin = self._text_of(row), self.env["highlevel.twin"].search([("kind", "=", "note"), ("code", "=", row["id"])])
        if twin:
            return self._note_changed(twin, text)
        if not lead or not text:
            return None
        code = row.get("userId") or (row.get("createdBy") or {}).get("userId") or ""
        author = self._user_of(code).partner_id
        message = self.env["mail.message"].create({
            "model": "crm.lead", "res_id": lead.id, "message_type": "comment", "subtype_id": self.env.ref("mail.mt_note").id, "body": plaintext2html(text),
            "date": moment(row["dateAdded"]), "author_id": author.id,
            "email_from": author.email_formatted if author else self._name_of(code) or _("GoHighLevel")})
        twin.create({
            "kind": "note", "number": message.id, "code": row["id"], "contact": lead.highlevel_contact, "agreed": {"text": [text, message._highlevel_text()]}})
        if not first:
            self.env["highlevel.trip"]._note("note", lead, _("Note: %s", text[:80]))
        return message

    def _note_changed(self, twin, text):
        """Somebody changed a note there. If it was changed here too, the one from here counts, and is on its way."""
        message, (there, here) = self.env["mail.message"].browse(twin.number).exists(), twin.agreed["text"]
        if plain("text", text) == plain("text", there) or not message or plain("text", message._highlevel_text()) != plain("text", here):
            return None
        message.body = plaintext2html(text)
        twin.agreed = {"text": [text, message._highlevel_text()]}
        return message
