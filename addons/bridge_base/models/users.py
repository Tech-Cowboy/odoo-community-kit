"""If a database has more than one company, the bridge belongs to one of them. And how Enterprise knows whose login is whose."""
from odoo import models
from odoo.tools import email_normalize


class Users(models.Model):
    _inherit = "res.users"

    def _bridge_company(self):
        """The company of whoever runs the queue, which is the first one of the database. The employees that the bridge brings are made there."""
        return self.env.ref("staff_bridge.cron_queue").sudo().user_id.company_id

    def _has_bridge(self, company_ids):
        """For the access lines of what comes over the bridge: whoever works only in other companies doesn't see it."""
        return self._bridge_company().id in company_ids

    def _bridge_address(self):
        """How somebody with a login here is recognized in Enterprise: by the login, which is an email address if the Staff Bridge made it.

        Everybody can change the email address in their own preferences, and with the one of a colleague they would be that colleague over there. So
        that address only counts for whoever may change logins anyway, like the first administrator, whose login is often just a word."""
        if not self:
            return ""
        user = self.sudo()
        return email_normalize(user.login) or user.has_group("base.group_erp_manager") and email_normalize(user.email or "") or user.login
