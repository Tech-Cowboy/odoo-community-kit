"""Notes and emails. Both sides show the whole conversation, but only Enterprise writes to the applicant.

Every message has an id that is the same everywhere, the Message-ID of emails. The copy keeps it, so either side can tell what it already has."""
import re

from markupsafe import Markup

from odoo import _, api, fields, models, tools
from odoo.exceptions import UserError

from .files import FILES

TALK = [("model", "=", "hr.applicant"), "|", ("message_type", "in", ["comment", "email", "email_outgoing", "auto_comment"]),
        "&", ("message_type", "=", "notification"), ("partner_ids", "!=", False)]
MENTION = re.compile(r'\sdata-oe-(?:model|id)="[^"]*"')  # “@Dana” is a link to a record number, and that is somebody else on the other side


class Applicant(models.Model):
    _inherit = "hr.applicant"

    def message_post(self, **values):
        """Somebody wrote something here: it goes into the conversation there as well."""
        message = super().message_post(**values)
        if message.message_type in ("comment", "email") and self.sudo().bridge_on and not self.env.context.get("from_bridge"):
            self.env["staff.bridge.job"].sudo()._add_work("out", "applicant_message", message.id)
        return message

    def _notify_get_recipients(self, message, **kwargs):
        """Colleagues hear from us. Everybody outside, the applicant above all, gets the message from Enterprise."""
        people = super()._notify_get_recipients(message, **kwargs)
        return [one for one in people if not one["share"]] if self[:1].sudo().bridge_on else people

    # ------------------------------------------------------------ Enterprise -> Community
    def _bridge_talk_in(self, contact):
        """Copy what was said there. Returns how many messages are new."""
        ask = self.env["staff.bridge.enterprise"]._ask
        rows = ask("mail.message", "search_read", domain=[*TALK, ("res_id", "=", self.bridge_number)], order="id", fields=[
            "message_id", "date", "subject", "body", "email_from", "message_type", "partner_ids", "attachment_ids"])
        known = self.env["mail.message"].search([("message_id", "in", [row["message_id"] for row in rows])]).mapped("message_id")
        rows = [row for row in rows if row["message_id"] not in known]
        numbers = [row["id"] for row in rows]
        notes = ask("mail.message", "search", domain=[("id", "in", numbers), ("subtype_id.internal", "=", True)]) if rows else []
        files = {file.bridge_file: file.id for file in self._bridge_files()}
        for row in rows:
            self.with_context(mail_post_autofollow_author_skip=True).message_post(
                body=Markup(MENTION.sub("", row["body"] or "")), subject=row["subject"], date=row["date"], message_id=row["message_id"],
                message_type=row["message_type"], subtype_xmlid="mail.mt_note" if row["id"] in notes else "mail.mt_comment",
                email_from=row["email_from"], partner_ids=self.partner_id.ids if contact in row["partner_ids"] else [],
                attachment_ids=[files[number] for number in row["attachment_ids"] if number in files])
        return len(rows)

    # ------------------------------------------------------------ Community -> Enterprise
    @api.model
    def _bridge_talk_out(self, number):
        message = self.env["mail.message"].browse(number).exists()
        applicant = self.browse(message.res_id).exists()
        if not message or not applicant:
            return _("Deleted in the meantime")
        if not applicant.bridge_number:
            raise UserError(_("The applicant isn't there yet. The message follows after them."))
        ask = self.env["staff.bridge.enterprise"]._ask
        rows = applicant._bridge_rows([("id", "=", applicant.bridge_number)])
        if not rows or ask("mail.message", "search_count", domain=[("message_id", "=", message.message_id)]):
            return _("%s. Nothing to do any more", applicant.partner_name)
        files = message.attachment_ids.filtered_domain(FILES)
        files._bridge_files_out(applicant.bridge_number)
        outside = (message.partner_ids | message.partner_cc_ids).filtered(lambda one: one.partner_share and one.email_normalized)
        to = [rows[0]["contact"] if one == applicant.partner_id and rows[0]["contact"] else self._bridge_contact_there(one) for one in outside]
        # It appears there under the name of whoever wrote it, and an email goes out in that name too. Enterprise finds out by the address who that is,
        # so it gets the one they log in with. An address that somebody could have given themselves must not make them somebody else.
        author, writer = {"email_from": message.email_from}, message.author_id.main_user_id
        if writer:
            address = writer._bridge_address()
            author = {"email_from": tools.formataddr((writer.name, address))} if "@" in address else {**author, "author_id": False}
        ask("hr.applicant", "message_post", ids=[applicant.bridge_number], context={"mail_post_autofollow_author_skip": True},
            body=MENTION.sub("", message.body or ""), body_is_html=True, date=fields.Datetime.to_string(message.date), message_id=message.message_id,
            subject=message.subject or (_("Your application: %s", applicant.job_id.name or applicant.partner_name) if to else False),
            message_type="comment", subtype_xmlid="mail.mt_note" if message.subtype_id.internal else "mail.mt_comment",
            partner_ids=to, attachment_ids=files.mapped("bridge_file"), **author)
        return _("%s. Email sent from there", applicant.partner_name) if to else _("%s. Note sent", applicant.partner_name)

    @api.model
    def _bridge_contact_there(self, partner):
        """Somebody else who gets the email too."""
        ask = self.env["staff.bridge.enterprise"]._ask
        found = ask("res.partner", "search", domain=[("email_normalized", "=", partner.email_normalized)], limit=1)
        return (found or ask("res.partner", "create", vals_list=[{"name": partner.name, "email": partner.email}]))[0]


class Composer(models.TransientModel):
    _inherit = "mail.compose.message"

    def _manage_mail_values(self, mail_values_all):
        """An email to many applicants at once. For those who are also in Enterprise it becomes a message, and Enterprise sends it."""
        found = super()._manage_mail_values(mail_values_all)
        if self.composition_mode == "mass_mail" and self.model == "hr.applicant":
            for applicant in self.env["hr.applicant"].browse(list(found)).filtered("bridge_on"):
                mail = found.pop(applicant.id)
                if mail.get("state") != "cancel":
                    applicant.message_post(
                        body=Markup(mail["body"] or mail["body_html"]), subject=mail["subject"], message_type="comment", subtype_xmlid="mail.mt_comment",
                        partner_ids=[command[1] for command in mail["recipient_ids"]], attachment_ids=[command[1] for command in mail["attachment_ids"]])
        return found
