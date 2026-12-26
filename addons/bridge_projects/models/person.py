from odoo import api, fields, models
from odoo.tools import email_normalize


class ResUsers(models.Model):
    """In Odoo, a task can only be given to somebody with a login. Whoever has one on both sides, with the same email address, is a real assignee on
    both. Whoever has one only here shows up in Enterprise as a tag with their name."""
    _name = "res.users"
    _inherit = ["res.users", "bridge.guard"]

    bridge_user = fields.Integer("Login in Enterprise", copy=False, readonly=True, groups="base.group_erp_manager")

    @api.model
    def _bridge_staff(self):
        """Everybody with a login here who works for the company that has the bridge."""
        return self.sudo().search([("share", "=", False), ("company_ids", "in", self._bridge_company().id)], order="id desc")

    @api.model
    def _bridge_match(self):
        """Look up again who has a login over there. Returns {number: name} of everybody there."""
        rows = self.env["staff.bridge.enterprise"]._ask(
            "res.users", "search_read", domain=[("share", "=", False)], fields=["name", "login", "email"], order="id")
        numbers = {}
        for name in ("email", "login"):  # the login counts, if both are there: an email address can be changed by everybody
            numbers.update({email_normalize(row[name]): row["id"] for row in rows if email_normalize(row[name] or "")})
        for user in self._bridge_staff():
            number = numbers.get(user._bridge_address(), 0)
            if user.bridge_user != number:
                user.bridge_user = number
        return {row["id"]: row["name"] for row in rows}

    @api.model
    def _bridge_people(self):
        """({number in Enterprise: user}, {name: user}): who is on both sides, and who is only here."""
        users = self._bridge_staff()
        return {user.bridge_user: user for user in users if user.bridge_user}, {user.name.strip(): user for user in users if not user.bridge_user}
