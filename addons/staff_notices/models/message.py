"""The outbox: one line for every email and every text about a notice.

The line comes first and is unique, so nobody gets the same notice twice by the same way, whoever presses what how often. A job in the
background sends it. What it needs to know, it looks up at that moment: somebody may have read the notice in the meantime, taken back
their yes, or it is night by now."""
import logging

from psycopg2 import OperationalError

from odoo import api, fields, models
from odoo.tools import formataddr

from .words import count

_logger = logging.getLogger(__name__)
PORTION = 50


class StaffNoticeMessage(models.Model):
    _name = "staff.notice.message"
    _inherit = "staff.notice.reach"
    _description = "Email or Text About a Notice"
    _order = "id desc"

    reader_id = fields.Many2one("staff.notice.reader", "To", required=True, index=True, ondelete="cascade")
    notice_id = fields.Many2one(related="reader_id.notice_id")
    version_id = fields.Many2one("staff.notice.version", "Wording", required=True, ondelete="cascade")
    number = fields.Integer("Reminder", help="0 is the first one.")
    way = fields.Selection([("email", "Email"), ("text", "Text")], required=True)
    at = fields.Datetime("Not before", required=True)
    state = fields.Selection([
        ("waiting", "Waiting"), ("sent", "Sent"), ("practice", "Practice"), ("failed", "Did not go out"), ("dropped", "Not needed"),
    ], default="waiting", required=True, index=True)
    why = fields.Char("What happened")
    address = fields.Char("Went to", help="The email address or number it was really sent to. Whoever has it could open the link.")
    mail_id = fields.Many2one("mail.mail", ondelete="set null", index="btree_not_null")
    sms_id = fields.Many2one("sms.sms", ondelete="set null", index="btree_not_null")

    _once = models.UniqueIndex("(reader_id, version_id, way, number)")

    @api.model
    def _put(self, readers):
        """What has to be sent to these people. Whatever still waits for them, like a text at night, is replaced by it."""
        self.sudo().search([("reader_id", "in", readers.ids), ("state", "=", "waiting")])._end("dropped", self.env._("A newer one took its place."))
        lines = []
        for reader in readers.sudo():
            notice, person = reader.notice_id, reader.employee_id
            ways = [("email", notice.by_email and self._email_of(person)), ("text", notice._texts_on() and self._number_of(person))]
            line = {"reader_id": reader.id, "version_id": reader.version_id.id, "number": reader.reminders, "at": fields.Datetime.now()}
            lines += [{**line, "way": way} for way, address in ways if address]
        self.sudo().create(lines)
        if lines:
            self.env.ref("staff_notices.cron_notices").sudo()._trigger()

    @api.model
    def _send_waiting(self):
        """In portions, so that 300 people hold up nobody, and so that one that fails doesn't stop the others."""
        domain = [("state", "=", "waiting"), ("at", "<=", fields.Datetime.now())]
        while portion := self.search(domain, limit=PORTION, order="id"):
            for message in portion:
                try:
                    with self.env.cr.savepoint():
                        message._send()
                except OperationalError:  # somebody else changed the same line at this moment. The job starts over, at the latest within the hour
                    raise
                except Exception:  # an address nobody thought of. It has to show on the notice, and the next ones still have to go out
                    _logger.exception("Notices: message %s could not be sent", message.id)
                    message._end("failed", self.env._("Odoo could not send it. The server log says why."))
            if not self.env["ir.cron"]._commit_progress(len(portion), remaining=self.search_count(domain)):
                break

    def _end(self, state, why=False):
        self.write({"state": state, "why": why})

    def _comes_too_late(self):
        """A text that waits for the morning, of a notice that is over by then. With a later end, it still goes out."""
        until = self.notice_id.until
        return self.state == "waiting" and bool(until) and self.at >= until

    def _gets_there(self):
        """As far as anybody can know."""
        return self.state in ("waiting", "sent", "practice") and not self._comes_too_late()

    def _send(self):
        reader = self.reader_id
        if reader.read_on or not reader._is_open() or reader.version_id != self.version_id:
            return self._end("dropped", self.env._("They had read it by then, or it was over."))
        # What the person gets is in their language. What the manager reads on the notice isn't.
        theirs = reader.with_company(reader.notice_id.company_id).with_context(lang=self._lang_of(reader.employee_id))
        return self._send_email(theirs) if self.way == "email" else self._send_text(theirs)

    # ---- by email ----------------------------------------------------------------------------------------------------------------------
    def _send_email(self, reader):
        notice, person = reader.notice_id, reader.employee_id
        if not (address := self._email_of(person)):
            return self._end("dropped", self.env._("They have no email address any more."))
        writer = notice.author_id.email_formatted
        mail = reader.env["mail.mail"].create({
            "subject": reader._subject(bool(self.number)), "body_html": reader.env["ir.qweb"]._render("staff_notices.email", reader._page_values()),
            "email_to": formataddr((person.name, address)), "email_from": notice.company_id.email_formatted or writer, "reply_to": writer or notice.company_id.email_formatted,
            "auto_delete": True, "headers": repr({"X-Auto-Response-Suppress": "OOF, AutoReply"}),
        })
        self.write({"state": "sent", "why": False, "address": address, "mail_id": mail.id})
        self.env.ref("mail.ir_cron_mail_scheduler_action")._trigger()

    # ---- as a text ---------------------------------------------------------------------------------------------------------------------
    def _send_text(self, reader):
        notice, person, now = reader.notice_id, reader.employee_id, fields.Datetime.now()
        company, number = notice.company_id, self._number_of(person)
        if not notice._texts_on():
            return self._end("dropped", self.env._("Texts are switched off."))
        if not number:
            return self._end("dropped", self.env._("They don't want texts any more."))
        if self.env["phone.blacklist"].search_count([("number", "=", number)], limit=1):
            return self._end("dropped", self.env._("This number is on the list of those who don't want texts."))
        if (morning := self._daytime(now, company, self._zone(person, company, notice.author_id))) > now:
            self.env.ref("staff_notices.cron_notices")._trigger(morning)
            return self.write({"at": morning})
        if company.notice_texts == "practice":
            return self._end("practice", self.env._("Practice: no text was sent."))
        words = reader._text(company, reader.name, reader._link())
        sms = reader.env["sms.sms"].create({"number": number, "body": words, "sms_type": "alert"})
        self.env["sms.tracker"].create({"sms_uuid": sms.uuid, "notice_message_id": self.id})
        self.write({"state": "sent", "why": False, "address": number, "sms_id": sms.id})

    @api.model
    def _texts_for(self, notice, people):
        """How many texts the phone company would count for these people."""
        link = f"{notice.get_base_url()}/notice/{'x' * 22}"  # every key has the same length
        by_language = {}
        for person in people:
            by_language.setdefault(self._lang_of(person), []).append(person)
        total = 0
        for lang, group in by_language.items():
            theirs = notice.with_context(lang=lang)
            total += count(theirs._text(notice.company_id, theirs.name or "", link)) * len(group)
        return total


class MailMail(models.Model):
    _inherit = "mail.mail"

    def write(self, vals):
        """An email that didn't get out has to show on the notice, not only in Odoo's technical list. But Odoo marks a mail "exception" for
        a moment, with "Error without exception…", just before it goes out, and "sent" right after. So a failure shown here is taken back
        the moment the mail really leaves, or every email that arrived would stand on the notice as failed."""
        done = super().write(vals)
        Message = self.env["staff.notice.message"].sudo()
        if vals.get("state") == "exception":
            for mail in self:
                Message.search([("mail_id", "=", mail.id)])._end("failed", mail.failure_reason or self.env._("The mail server didn't take it."))
        elif vals.get("state") == "sent":
            for mail in self:
                Message.search([("mail_id", "=", mail.id)])._end("sent", False)
        elif vals.get("failure_reason") and "state" not in vals:
            for mail in self:
                Message.search([("mail_id", "=", mail.id)])._end("failed", mail.failure_reason)
        return done


class SmsTracker(models.Model):
    """Odoo's own way to follow a text: it says so here when the text service took it or didn't, and once more when the service reports later
    that it arrived, or that nobody could be reached. The text itself is cleared away soon, this isn't."""
    _inherit = "sms.tracker"

    notice_message_id = fields.Many2one("staff.notice.message", ondelete="cascade", index="btree_not_null")

    def _action_update_from_sms_state(self, sms_state, failure_type=False, failure_reason=False):
        super()._action_update_from_sms_state(sms_state, failure_type=failure_type, failure_reason=failure_reason)
        if sms_state in ("error", "canceled"):
            self._notice_failed(failure_type, failure_reason)
        elif sms_state != "outgoing":
            self.notice_message_id._end("sent")

    def _action_update_from_provider_error(self, provider_error, failure_reason=False):
        error_status, failure_type, failure_reason = super()._action_update_from_provider_error(provider_error, failure_reason=failure_reason)
        self._notice_failed(failure_type, failure_reason)
        return error_status, failure_type, failure_reason

    def _notice_failed(self, failure_type, failure_reason):
        reasons = dict(self.env["mail.notification"]._fields["failure_type"]._description_selection(self.env))
        known = failure_type not in (False, None, "unknown") and reasons.get(failure_type)
        self.notice_message_id._end("failed", known or failure_reason or self.env._("The text service didn't take it."))
