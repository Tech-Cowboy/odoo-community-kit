"""What a lead here knows about its other half in Enterprise, and noticing what people change."""
from odoo import _, api, fields, models

from .names import NAMED, PLAIN

WATCHED = {*PLAIN, *NAMED, "tag_ids", "user_id", "type", "active", "probability", "partner_id"}


class Lead(models.Model):
    _name = "crm.lead"
    _inherit = ["crm.lead", "bridge.guard"]

    bridge_lead = fields.Integer("Lead in Enterprise", copy=False, readonly=True)
    # {what: [how it looked there, how it looked here]} when both sides last agreed. What differs from this was changed since.
    bridge_agreed = fields.Json(copy=False, groups="base.group_system")
    bridge_with = fields.Char("With, in Enterprise", copy=False, readonly=True, help="Who has this lead in Enterprise, if they have no login here")
    bridge_missing = fields.Char(copy=False, readonly=True)  # a stage or team with this name doesn't exist there
    bridge_trouble = fields.Char(compute="_compute_bridge_trouble")

    _bridge_once = models.UniqueIndex("(bridge_lead) WHERE bridge_lead > 0")

    # ------------------------------------------------------------ which leads travel
    @api.model
    def _bridge_teams(self):
        """None: no lead travels. An empty list: all of them. Else the names of the sales teams, in small letters."""
        settings = self.env["ir.config_parameter"].sudo()
        which = settings.get_str("bridge_leads.which")
        if which not in ("all", "teams") or not settings.get_str("staff_bridge.key"):
            return None
        return [] if which == "all" else [name.strip().lower() for name in settings.get_str("bridge_leads.teams").split(",")]

    @api.model
    def _bridge_wanted(self, team):
        teams = self._bridge_teams()
        return teams is not None and (not teams or bool(team) and team.strip().lower() in teams)

    def _bridge_travels(self):
        """Those that Enterprise knows, or should know. A lead that made the trip once stays in step, also in another team. Those of another
        company in this database are none of Enterprise's business."""
        if self._bridge_teams() is None:
            return self.browse()
        company = self.env["res.users"]._bridge_company()
        return self.filtered(lambda lead: lead.bridge_lead or lead.sudo().company_id <= company and self._bridge_wanted(
            lead.sudo().team_id.with_context(lang=None).name))

    @api.depends("bridge_lead")
    def _compute_company_id(self):
        """Odoo shows a lead without a company to the salespeople of every company. One that Enterprise knows belongs to the company of the bridge."""
        super()._compute_company_id()
        for lead in self.filtered(lambda lead: lead.bridge_lead and not lead.company_id):
            lead.company_id = self.env["res.users"]._bridge_company()

    @api.depends("user_id", "type")
    def _compute_team_id(self):
        """When somebody takes a lead, Odoo moves it to their own sales team. The people here are in none of Enterprise's teams, so every lead
        that is taken here would leave its team over there. One that came from there keeps its team, until somebody changes it on purpose."""
        super(Lead, self.filtered(lambda lead: not lead.bridge_lead or not lead.team_id))._compute_team_id()

    # ------------------------------------------------------------ something changed here: tell Enterprise
    @api.model_create_multi
    def create(self, vals_list):
        leads = super().create(vals_list)
        if not self.env.context.get("from_bridge"):
            leads._bridge_tell()
            if "iap_enrich_done" in self._fields:  # Odoo's paid lead enrichment: Enterprise does it, and nobody pays for it twice
                leads._bridge_travels().sudo().iap_enrich_done = True
        return leads

    def write(self, vals):
        result = super().write(vals)
        if self.env.context.get("from_bridge"):
            return result
        if vals.get("user_id"):  # taken over by somebody here
            self.sudo().filtered("bridge_with").bridge_with = False
        if WATCHED & vals.keys():
            self._bridge_tell()
        return result

    def unlink(self):
        gone = [] if self.env.context.get("from_bridge") else self._bridge_travels().filtered("bridge_lead").mapped("bridge_lead")
        result = super().unlink()
        for number in gone:
            self.env["staff.bridge.job"].sudo()._add_work("out", "lead_gone", number)
        return result

    def _bridge_tell(self):
        for lead in self._bridge_travels():
            self.env["staff.bridge.job"].sudo()._add_work("out", "lead", lead.id)

    # ------------------------------------------------------------ nobody should believe that something arrived when it didn't
    def _compute_bridge_trouble(self):
        """What is still on its way after a first try. An answer to a customer that nobody got is the worst case, so it comes first."""
        jobs = self.env["staff.bridge.job"].sudo()
        late = [("direction", "=", "out"), ("state", "!=", "done"), ("tries", ">", 0)]
        travelling = self._bridge_travels()
        for lead in self:
            lead.bridge_trouble = False
            if lead not in travelling:
                continue
            said = jobs.search([*late, ("kind", "=", "lead_message"), ("number", "in", lead.sudo().message_ids.ids)], limit=1)
            last = jobs.search([("direction", "=", "out"), ("kind", "=", "lead"), ("number", "=", lead.id)], limit=1)  # the newest
            why = ((said or last).result or "").split("{")[0].strip(" :")  # the technical part is in the queue
            if said:
                lead.bridge_trouble = _("Something written here has not reached Enterprise yet, so no customer got it. %s", why)
            elif last.state != "done" and last.tries:
                lead.bridge_trouble = _("The last change has not reached Enterprise yet. %s", why)
            elif lead.bridge_missing:
                lead.bridge_trouble = _("Enterprise has no %s, so that part is only shown here. Somebody has to make it there.", lead.bridge_missing)
