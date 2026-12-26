"""The last lock on the door: whatever tries to email the customer of a lead that travels from here, it doesn't leave.

The conversation at a lead already keeps outsiders out. These two catch the ways around it: writing to many leads at once, and
automation rules or templates that make an email directly."""
from odoo import _, api, models
from odoo.exceptions import UserError


class Composer(models.TransientModel):
    _inherit = "mail.compose.message"

    def _action_send_mail_mass_mail(self, res_ids, auto_commit=False):
        if self.model == "crm.lead" and self.env["crm.lead"].browse(res_ids)._bridge_travels():
            raise UserError(_(
                "These leads are shared with Enterprise, and Enterprise writes to the customers. "
                "Write to many of them at once there, or answer one lead at a time here."))
        return super()._action_send_mail_mass_mail(res_ids, auto_commit=auto_commit)


class Mail(models.Model):
    _inherit = "mail.mail"

    @api.model_create_multi
    def create(self, vals_list):
        mails = super().create(vals_list)
        about = mails.filtered(lambda mail: mail.model == "crm.lead" and mail.res_id)
        leads = self.env["crm.lead"].sudo().browse(about.mapped("res_id")).exists()._bridge_travels() if about else self.env["crm.lead"]
        for mail in about.filtered(lambda mail: mail.res_id in leads.ids):
            if mail.email_to or mail.email_cc or any(mail.recipient_ids.mapped("partner_share")):
                mail.write({"state": "cancel", "failure_reason": _("This lead is shared with Enterprise, and Enterprise writes to the customer.")})
        return mails
