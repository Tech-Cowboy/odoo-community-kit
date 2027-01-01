"""What a lead here knows about its other half in GoHighLevel, and noticing what people change."""
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

WATCHED = {
    "name", "stage_id", "team_id", "expected_revenue", "user_id", "lost_reason_id", "active", "probability", "type", "contact_name", "partner_name",
    "email_from", "phone", "partner_id"}


class Lead(models.Model):
    _name = "crm.lead"
    _inherit = ["crm.lead", "highlevel.guard"]

    highlevel_id = fields.Char("Opportunity in GoHighLevel", copy=False, readonly=True)
    highlevel_contact = fields.Char("Contact in GoHighLevel", copy=False, readonly=True, index="btree_not_null")
    highlevel_agreed = fields.Json(copy=False, groups=fields.NO_ACCESS)  # what both sides last agreed on, see values.py
    highlevel_since = fields.Datetime(copy=False, readonly=True)  # in step since. Notes from before stay where they are
    highlevel_heard = fields.Boolean(copy=False, readonly=True)  # the notes that were there already have been brought over
    highlevel_gone = fields.Boolean("Not in GoHighLevel any more", copy=False, readonly=True)
    highlevel_kept = fields.Boolean("Stays in Odoo", copy=False, readonly=True)  # an administrator decided not to send it
    highlevel_owner = fields.Char(
        "With, in GoHighLevel", copy=False, readonly=True, help="Who has this lead in GoHighLevel, if that isn't the salesperson here")
    highlevel_steps = fields.Boolean(compute="_compute_highlevel_steps")
    highlevel_line = fields.Char(compute="_compute_highlevel_line")
    highlevel_late = fields.Boolean(compute="_compute_highlevel_line")
    highlevel_mark = fields.Char(compute="_compute_highlevel_line")  # "well", "moves", "rests" or "late", for its sign

    _highlevel_once = models.UniqueIndex("(highlevel_id) WHERE highlevel_id IS NOT NULL")

    # ------------------------------------------------------------ team and step
    @api.depends("team_id")
    def _compute_highlevel_steps(self):
        for lead in self:
            lead.highlevel_steps = lead.sudo().team_id.highlevel_on

    @api.depends("user_id", "type")
    def _compute_team_id(self):
        """When somebody takes a lead, Odoo moves it to their own sales team. A lead from GoHighLevel would leave its pipeline that way, over
        there too. So it keeps its team, until somebody changes the team on purpose."""
        super(Lead, self.filtered(lambda lead: not lead.sudo().team_id.highlevel_on))._compute_team_id()

    @api.depends("team_id", "type")
    def _compute_stage_id(self):
        """A lead that is moved into one of these teams starts at the first step of that pipeline, not at one of Odoo's general steps."""
        super()._compute_stage_id()
        for lead in self.filtered(lambda lead: lead.sudo().team_id.highlevel_on and lead.team_id not in lead.sudo().stage_id.team_ids):
            lead.stage_id = lead._stage_find(domain=[("fold", "=", False)])

    def _stage_find(self, team_id=False, domain=None, order="sequence, id", limit=1):
        teams = self.env["crm.team"].sudo().browse(team_id or []) | self.sudo().team_id
        if teams and all(teams.mapped("highlevel_on")):
            domain = [*(domain or []), ("team_ids", "!=", False)]  # "Won" means the one of this pipeline
        return super()._stage_find(team_id=team_id, domain=domain, order=order, limit=limit)

    # ------------------------------------------------------------ something changed here: tell GoHighLevel
    @api.model_create_multi
    def create(self, vals_list):
        leads = super().create(vals_list)
        leads._highlevel_tell()
        return leads

    def write(self, vals):
        result = super().write(vals)
        if WATCHED & vals.keys():
            self._highlevel_tell()
        return result

    def unlink(self):
        """A lead that is deleted here is given up there, where somebody can bring it back. Its follow-ups there stay as they are."""
        known = self.sudo().filtered(lambda lead: lead.highlevel_id and not lead.highlevel_gone)
        gone = [(lead.highlevel_id, lead.name) for lead in known] if self.env["highlevel.account"]._running(paused=True) else []
        result = super(Lead, self.with_context(highlevel_quiet=True)).unlink()
        for code, name in gone:
            self.env["highlevel.twin"].sudo().create({"kind": "gone", "code": code})
            self.env["highlevel.trip"].sudo()._add("gone", code=code, about=name)
        return result

    def _highlevel_travels(self, paused=False):
        """Leads that GoHighLevel knows, or should know. One that was deleted there goes again when it is brought back here."""
        if not self.env["highlevel.account"]._running(paused):
            return self.browse()
        chosen = self.env["crm.team"]._highlevel_chosen().mapped("highlevel_id")
        return self.sudo().filtered(
            lambda lead: lead._highlevel_pipeline() in chosen if lead.highlevel_id and not lead.highlevel_gone
            else lead.active and lead.type == "opportunity" and lead.team_id.highlevel_on and not lead.highlevel_kept)

    def _highlevel_pipeline(self):
        """The pipeline that it is in over there."""
        return ((self.highlevel_agreed or {}).get("step") or [""])[0].partition("/")[0]

    def _highlevel_tell(self):
        if not self.env.context.get("highlevel_quiet"):
            for lead in self._highlevel_travels():
                # Without email and phone, somebody is probably still typing. Those say whether GoHighLevel knows this contact.
                self.env["highlevel.trip"].sudo()._add("lead", lead, lead=lead, later=0 if lead.highlevel_id or lead.email_from or lead.phone else 1)

    def _highlevel_tell_again(self, allowed=False):
        """The look found something that has not gone out. What GoHighLevel refused is tried again once in an hour. That is the same change as
        before and no new one, so it isn't counted when a lot changes at once."""
        now, trips = fields.Datetime.now(), self.env["highlevel.trip"].sudo()
        stuck = trips.search([("kind", "=", "lead"), ("number", "=", self.id), ("state", "=", "stuck")], limit=1)
        if not stuck:
            trips._add("lead", self, lead=self)
            if allowed:
                trips.search([("kind", "=", "lead"), ("number", "=", self.id), ("state", "=", "wait")]).allowed = True
        elif stuck.write_date < now - timedelta(hours=1):
            stuck.write({"state": "wait", "next_try": now})

    def message_new(self, msg_dict, custom_values=None):
        """Leads from incoming mail are written without a look at anybody's rights, with what somebody filled in at the team."""
        clean = {name: value for name, value in (custom_values or {}).items() if not name.startswith("highlevel_")}
        return super().message_new(msg_dict, custom_values=clean)

    def _merge_dependences(self, opportunities):
        """Two leads become one. If only the one that disappears is in GoHighLevel, the one that stays takes its place there."""
        head, other = self.sudo(), opportunities.sudo().filtered("highlevel_id")[:1]
        if other and not head.highlevel_id:
            names = [name for name in self._fields if name.startswith("highlevel_") and self._fields[name].store]
            values = {**{name: other[name] for name in names}, "highlevel_chosen": True}  # the one that stays may have other details, see person.py
            rest = self.env["highlevel.account"]._brings()
            other.with_context(**rest).write(dict.fromkeys(names, False))
            other.flush_recordset()
            head.with_context(**rest).write(values)
        return super()._merge_dependences(opportunities)

    # ------------------------------------------------------------ the line at the lead
    @api.depends("highlevel_id", "highlevel_gone", "highlevel_agreed", "team_id", "active")
    def _compute_highlevel_line(self):
        late = {}
        for trip in self.env["highlevel.trip"].sudo().search([("lead_id", "in", self.ids), ("state", "in", ("wait", "stuck"))], order="state desc, id"):
            late[trip.lead_id.id] = trip  # what somebody has to look at comes last, and so it wins
        account = self.env["highlevel.account"]._the_one()
        trouble = account.trouble or (_("An administrator has to answer a question first.") if account.question else "")
        rests = {"on": "", "paused": _("Paused. What changes here goes to GoHighLevel when an administrator clicks “Go on”.")}.get(
            account.state, _("GoHighLevel is not connected right now, so what changes here stays here."))
        chosen = self.env["crm.team"]._highlevel_chosen().mapped("highlevel_id")
        for lead in self:
            trip, known = late.get(lead._origin.id), lead.sudo().highlevel_id
            stuck, why = trip and trip.state == "stuck", trip and (trip.why or trouble)
            if lead.highlevel_gone:
                mark, line = "rests", _("Not in GoHighLevel any more. Restore the lead, and it goes there again.")
            elif stuck:
                mark, line = "late", _("The last change did not get to GoHighLevel. %s", trip.why or "")
            elif rests and (known or lead.active and lead.highlevel_steps and not lead.highlevel_kept):
                mark, line = "rests", rests
            elif known and lead.sudo()._highlevel_pipeline() not in chosen:
                mark, line = "rests", _("Its pipeline does not travel any more, so what changes here stays here.")
            elif why:
                mark, line = "late", _("The last change is waiting to go to GoHighLevel. %s", why)
            elif trip and known:
                mark, line = "moves", _("The last change is on its way to GoHighLevel.")
            elif known:
                other = lead.sudo()._highlevel_different()
                mark, line = "well", _("In step with GoHighLevel, except what is different there: %s", other) if other else _("In step with GoHighLevel")
            elif lead.highlevel_kept:
                mark, line = "rests", _("Stays in Odoo. An administrator decided not to send it to GoHighLevel.")
            elif lead.active and lead.highlevel_steps:
                mark, line = "moves", _("Goes to GoHighLevel in a moment.")
            else:
                mark, line = False, False
            lead.highlevel_mark, lead.highlevel_line, lead.highlevel_late = mark, line, mark == "late"

    def action_highlevel_open(self):
        """This contact, on GoHighLevel's own page."""
        self.ensure_one()
        self.check_access("read")
        address = self.env["highlevel.account"].sudo()._the_one()._address_of(self.sudo())
        if not address:
            raise UserError(_("GoHighLevel has no contact for this lead yet."))
        return {"type": "ir.actions.act_url", "url": address, "target": "new"}
