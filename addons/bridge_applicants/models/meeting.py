"""Interviews. They are planned here, and stay in the calendar here. What the applicant has to know, Enterprise sends."""
from odoo import api, models


class Applicant(models.Model):
    _inherit = "hr.applicant"

    def _bridge_letter(self, subject, body, **author):
        """Becomes a message about them, and Enterprise sends it."""
        self.message_post(subject=subject, body=body, message_type="comment", subtype_xmlid="mail.mt_comment", partner_ids=self.partner_id.ids, **author)


class Meeting(models.Model):
    _inherit = "calendar.event"

    @api.model_create_multi
    def create(self, vals_list):
        """Odoo puts a copy of the resume into the meeting, and there every colleague can open it. So for those who are also in Enterprise
        we take it out again. Interviewers open it from the applicant."""
        meetings = super().create(vals_list)
        shared = meetings.sudo().filtered("applicant_id.bridge_on")
        self.env["ir.attachment"].sudo().search([
            ("res_model", "=", "calendar.event"), ("res_id", "in", shared.ids),
            ("checksum", "in", shared.applicant_id.attachment_ids.mapped("checksum"))]).unlink()
        return meetings

    def _notify_get_recipients(self, message, **kwargs):
        """The invitation, a new time, a reminder."""
        people, applicant = super()._notify_get_recipients(message, **kwargs), self[:1].sudo().applicant_id
        if not applicant.bridge_on or applicant.partner_id.id not in [one["id"] for one in people]:
            return people
        applicant._bridge_letter(message.subject, message.body, author_id=message.author_id.id, email_from=message.email_from)
        return [one for one in people if one["id"] != applicant.partner_id.id]


class CallOff(models.TransientModel):
    """Deleting a meeting asks whether the others should get an email about it. That one doesn't go through the meeting."""
    _inherit = "calendar.event.archive.or.unlink.wizard"

    def _send_mail(self):
        applicant = self.calendar_event_id.sudo().applicant_id
        if not applicant.bridge_on:
            return super()._send_mail()
        if applicant.partner_id in self.recipient_ids:
            applicant._bridge_letter(self.subject, self.body)
            self.recipient_ids -= applicant.partner_id
        if self.recipient_ids:  # the same as Odoo does, but the first builds of version 20 write to everybody in the meeting, whoever is in this field
            self.template_id.send_mail(self.calendar_event_id.id, email_layout_xmlid="mail.mail_notification_light", email_values={
                "subject": self.subject, "body_html": self.body, "email_from": self.env.user.email_formatted, "res_id": False,
                "recipient_ids": [(6, 0, self.recipient_ids.ids)]})
        return None


class CallOffSeveral(models.TransientModel):
    _inherit = "calendar.event.multi.archive.or.unlink.wizard"

    @api.model
    def _send_mails_from_template(self, events_to_notify):
        shared = events_to_notify.filtered(lambda meeting: meeting.sudo().applicant_id.bridge_on)
        for meeting in shared:
            self.env["calendar.event.archive.or.unlink.wizard"].create({"calendar_event_id": meeting.id})._send_mail()
        return super()._send_mails_from_template(events_to_notify - shared) if events_to_notify - shared else None
