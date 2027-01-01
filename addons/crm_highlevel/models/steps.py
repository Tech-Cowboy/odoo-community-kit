"""A pipeline in GoHighLevel is a sales team here, and its steps are the steps of that team alone.

So two pipelines can both have a step called "New lead", and what Odoo had before stays as it is. In GoHighLevel, "won" is a mark at an
opportunity. In Odoo it is a step, so every such team gets one more at the end."""
from odoo import _, api, fields, models

WON = "won"  # in place of the number of a step


class Team(models.Model):
    _name = "crm.team"
    _inherit = ["crm.team", "highlevel.guard"]

    highlevel_id = fields.Char("Pipeline in GoHighLevel", copy=False, readonly=True)
    highlevel_name = fields.Char(copy=False, readonly=True)  # its name there when we last looked
    highlevel_on = fields.Boolean("In step with GoHighLevel", copy=False, readonly=True)
    highlevel_filled = fields.Boolean(copy=False, readonly=True)  # its leads have been brought over since then
    highlevel_started = fields.Datetime(copy=False, readonly=True)  # when it was chosen. Again, if it was away for a while

    _highlevel_once = models.UniqueIndex("(highlevel_id) WHERE highlevel_id IS NOT NULL")

    @api.model
    def _highlevel_chosen(self):
        """The teams whose leads travel. One that somebody archives doesn't, until its pipeline is chosen again."""
        return self.sudo().search([("highlevel_on", "=", True), ("active", "=", True)])

    @api.model
    def _highlevel_follow(self, pipelines, company):
        """Make these pipelines the same here: a team for each, with the same steps in the same order. A name that somebody changed here stays,
        until it is changed there."""
        teams = self.sudo().with_context(active_test=False, lang=None)
        for place, line in enumerate(pipelines):
            team = teams.search([("highlevel_id", "=", line["id"])])
            if not team:
                taken = teams.search_count([("name", "=ilike", line["name"].strip())], limit=1)
                team = teams.create({
                    "name": f"{line['name']} (GoHighLevel)" if taken else line["name"], "company_id": company.id, "use_opportunities": True, "use_leads": False,
                    "sequence": 20 + place, "user_id": False, "highlevel_id": line["id"], "highlevel_name": line["name"]})
            elif team.highlevel_name != line["name"]:
                team.write({"name": line["name"], "highlevel_name": line["name"]})
            team._highlevel_follow_steps(line["stages"])
        return teams.search([("highlevel_id", "in", [line["id"] for line in pipelines])])

    def _highlevel_follow_steps(self, steps):
        stages = self.env["crm.stage"].sudo().with_context(lang=None)
        here = {stage.highlevel_id: stage for stage in stages.search([("team_ids", "in", self.ids), ("highlevel_id", "!=", False)])}
        steps = sorted(steps, key=lambda step: step.get("position") or 0)
        wanted = {f"{self.highlevel_id}/{step['id']}": (step["name"], place) for place, step in enumerate(steps, 1)}
        names = [name.strip().lower() for name, _place in wanted.values()]
        wanted[f"{self.highlevel_id}/{WON}"] = (_("Deal won") if _("Won").lower() in names else _("Won"), 1000)
        for code, (name, place) in wanted.items():
            stage = here.pop(code, None)
            if not stage:
                stages.create({
                    "name": name, "sequence": place, "team_ids": [(6, 0, self.ids)], "is_won": code.endswith(f"/{WON}"), "highlevel_id": code,
                    "highlevel_name": name})
            elif stage.sequence != place or stage.highlevel_name != name:
                stage.write({"sequence": place, **({"name": name, "highlevel_name": name} if stage.highlevel_name != name else {})})
        for stage in here.values():  # taken away there. A step that still has leads stays, folded, until they have moved
            if self.env["crm.lead"].sudo().with_context(active_test=False).search_count([("stage_id", "=", stage.id)], limit=1):
                stage.fold = True
            else:
                stage.unlink()


class Stage(models.Model):
    _name = "crm.stage"
    _inherit = ["crm.stage", "highlevel.guard"]

    highlevel_id = fields.Char("Step in GoHighLevel", copy=False, readonly=True)  # pipeline/step, or pipeline/won
    highlevel_name = fields.Char(copy=False, readonly=True)

    _highlevel_once = models.UniqueIndex("(highlevel_id) WHERE highlevel_id IS NOT NULL")

    @api.model
    def _highlevel_step(self, code):
        return self.sudo().search([("highlevel_id", "=", code)])

    @api.model
    def _get_visible_stages_domain(self, team_ids):
        """Odoo shows its general steps in every team. A pipeline from GoHighLevel looks the way it looks there."""
        domain = super()._get_visible_stages_domain(team_ids)
        teams = self.env["crm.team"].sudo().browse(team_ids)
        return domain & fields.Domain("team_ids", "!=", False) if teams and all(teams.mapped("highlevel_on")) else domain


class LostReason(models.Model):
    _name = "crm.lost.reason"
    _inherit = ["crm.lost.reason", "highlevel.guard"]

    highlevel_id = fields.Char("Reason in GoHighLevel", copy=False, readonly=True)

    @api.model
    def _highlevel_follow(self, rows):
        """The reasons of both sides, matched by name. What Odoo doesn't have yet is added."""
        reasons = self.sudo().with_context(active_test=False, lang=None).search([])
        known, names = {reason.highlevel_id for reason in reasons if reason.highlevel_id}, {}
        for reason in reasons.filtered(lambda reason: not reason.highlevel_id):
            names.setdefault(reason.name.strip().lower(), reason)
        for row in rows:
            if row["id"] in known or row.get("deleted"):
                continue
            if reason := names.pop(row["name"].strip().lower(), None):
                reason.highlevel_id = row["id"]
            else:
                reasons.create({"name": row["name"], "highlevel_id": row["id"]})

    def _highlevel_there(self, api):
        """The number of this reason in GoHighLevel. If it doesn't have it, it gets it now."""
        if not self.highlevel_id:
            self._highlevel_follow(api.call("GET", "/opportunities/lost-reason", limit=100)["lostReasons"])
        if not self.highlevel_id:
            self.highlevel_id = api.call("POST", "/opportunities/lost-reason", {"name": self.with_context(lang=None).name})["lostReason"]["id"]
        return self.highlevel_id
