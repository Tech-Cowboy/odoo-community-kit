from odoo import api, fields, models


class RefuseReason(models.TransientModel):
    """The Refuse dialog, for one applicant and for several. For those who are also in Enterprise the reason goes there,
    and Enterprise sends the email that belongs to it. Here one can only say whether there should be one."""
    _inherit = "applicant.get.refuse.reason"

    bridge_on = fields.Boolean(compute="_compute_bridge_on")

    @api.depends("applicant_ids")
    def _compute_bridge_on(self):
        for dialog in self:
            dialog.bridge_on = bool(dialog.applicant_ids) and all(applicant.bridge_on for applicant in dialog.applicant_ids)

    @api.depends("bridge_on")
    def _compute_send_mail(self):
        super()._compute_send_mail()
        for dialog in self.filtered("bridge_on"):
            dialog.send_mail = not dialog.applicant_without_email  # whether the reason has an email there, only Enterprise knows

    def action_refuse_reason_apply(self):
        everybody = (self.applicant_ids | self.duplicate_applicant_ids).sudo()
        everybody.bridge_refuse_email = False  # duplicates get no email in Odoo either
        self.applicant_ids.sudo().filtered("bridge_on").bridge_refuse_email = self.send_mail
        if self.bridge_on:
            self.send_mail = False
        return super().action_refuse_reason_apply()

    def _prepare_send_refusal_mails(self):
        """In a mixed selection, only those who are not in Enterprise get their email from here."""
        if not self.applicant_ids:  # the first builds of version 20 archive them before this, and then nobody would get one
            self = self.with_context(active_test=False)
        self.applicant_ids = self.applicant_ids.filtered(lambda applicant: not applicant.bridge_on)
        return super()._prepare_send_refusal_mails()
