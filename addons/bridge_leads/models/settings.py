from odoo import _, fields, models
from odoo.exceptions import UserError

from odoo.addons.staff_bridge.models.enterprise import EnterpriseError


class Settings(models.TransientModel):
    _inherit = "res.config.settings"

    bridge_leads_which = fields.Selection(
        [("none", "No leads"), ("all", "All leads"), ("teams", "Only leads of these sales teams")],
        string="Which leads travel", config_parameter="bridge_leads.which", default="none")
    bridge_leads_teams = fields.Char("Sales teams", config_parameter="bridge_leads.teams")

    def action_bridge_leads_start(self):
        """Save what is on the screen, say what it means, and bring over what is missing."""
        self.set_values()
        leads = self.env["crm.lead"].sudo().with_context(active_test=False, lang=None)
        teams = leads._bridge_teams()
        if teams is None and self.bridge_leads_which != "none":
            raise UserError(_("Fill in the connection to Enterprise first, at the top of this page."))
        kind = "success"
        try:
            there = self.env["staff.bridge.enterprise"]
            if teams is None:
                said = _("Saved. No lead travels. Leads that are here already stay here.")
            else:
                names = [row["name"].strip().lower() for row in there._ask("crm.team", "search_read", domain=[], fields=["name"])] if teams else []
                unknown = [name for name in teams if name not in names]
                count = there._ask("crm.lead", "search_count", domain=leads._bridge_open_there(teams))
                [me] = there._ask("res.users", "read", ids=[there._me()], fields=["company_id", "email"])
                [company] = there._ask("res.company", "read", ids=[me["company_id"][0]], fields=["email"])
                email = company["email"] or me["email"]
                said = _("Open leads in Enterprise that travel: %(count)s. Customers get answers from %(email)s.", count=count, email=email)
                queued = leads._bridge_compare()
                said += " " + (_("On their way now: %s.", queued) if queued else _("Both sides match."))
                if unknown:  # first, because Odoo shows two lines only
                    said, kind = _("Enterprise has no sales team called: %s.", ", ".join(unknown)) + " " + said, "warning"
        except EnterpriseError as error:
            said, kind = str(error), "danger"
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {"title": _("Leads"), "message": said, "type": kind, "sticky": True},
        }
