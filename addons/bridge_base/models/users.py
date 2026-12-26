"""If a database has more than one company, the bridge belongs to one of them."""
from odoo import models


class Users(models.Model):
    _inherit = "res.users"

    def _bridge_company(self):
        """The company of whoever runs the queue, which is the first one of the database. The employees that the bridge brings are made there."""
        return self.env.ref("staff_bridge.cron_queue").sudo().user_id.company_id

    def _has_bridge(self, company_ids):
        """For the access lines of what comes over the bridge: whoever works only in other companies doesn't see it."""
        return self._bridge_company().id in company_ids
