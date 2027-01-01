"""Checklists: what a kind of event needs, and how many days before or after. A plan is made from one of them."""

from odoo import api, fields, models

from ..examples import CHECKLISTS


class EventPlanChecklist(models.Model):
    _name = "event.plan.checklist"
    _description = "Checklist for events"
    _order = "sequence, name, id"

    name = fields.Char("Kind of event", required=True)
    about = fields.Char("What it is for")
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one("res.company", "Only for this company", help="Empty: every company can use it.")
    line_ids = fields.One2many("event.plan.checklist.line", "checklist_id", "To do", copy=True)
    moment_ids = fields.One2many("event.plan.checklist.moment", "checklist_id", "The day", copy=True)
    line_count = fields.Integer("Tasks", compute="_compute_counts")
    moment_count = fields.Integer("Lines for the day", compute="_compute_counts")

    @api.depends("line_ids", "moment_ids")
    def _compute_counts(self):
        for checklist in self:
            checklist.line_count = len(checklist.line_ids)
            checklist.moment_count = len(checklist.moment_ids)

    @api.model
    def _add_examples(self):
        """Put in the lists that come with the package, once. From then on they belong to whoever works with them."""
        if self.with_context(active_test=False).search_count([], limit=1):
            return
        text = self.env._
        for place, example in enumerate(CHECKLISTS, start=1):
            self.create({
                "name": text(example["name"]), "about": text(example["about"]), "sequence": place * 10,
                "line_ids": [fields.Command.create({
                    "days": days, "side": side, "area_id": self._area(text(area)).id, "name": text(name), "hint": text(hint) if hint else False,
                }) for days, side, area, name, hint in example["tasks"]],
                "moment_ids": [fields.Command.create({
                    "minutes": abs(minutes), "side": "before_" + of if minutes < 0 else "after_" + of, "lasts": lasts, "name": text(name),
                    "who": text(who) if who else False, "place": text(place_) if place_ else False, "note": text(note) if note else False,
                    "team_only": team_only,
                }) for minutes, of, lasts, name, who, place_, note, team_only in example["day"]],
            })

    @api.model
    def _area(self, name):
        """The tag with this name. Odoo's tags are shared by all projects, so an existing one is used again.

        Odoo gives a new tag a color by chance. Here they take turns, or two areas next to each other look the same. Not number 1: red means late.
        """
        Tag = self.env["project.tags"]
        found = Tag.search([("name", "=ilike", name.replace("\\", r"\\").replace("%", r"\%").replace("_", r"\_"))], limit=1)
        return found or Tag.create({"name": name, "color": 2 + Tag.search_count([]) % 10})


class EventPlanChecklistLine(models.Model):
    _name = "event.plan.checklist.line"
    _description = "Task on a checklist"
    _order = "offset, sequence, id"

    checklist_id = fields.Many2one("event.plan.checklist", required=True, index=True, ondelete="cascade")
    name = fields.Char("What to do", required=True, copy=True)
    days = fields.Integer("Days", default=7, required=True)
    side = fields.Selection([("before", "before the event"), ("after", "after the event")], "Before or after", default="before", required=True)
    offset = fields.Integer(compute="_compute_offset", store=True, help="Days from the event, below zero before it. Only used to put the lines in order.")
    sequence = fields.Integer(default=10)
    area_id = fields.Many2one("project.tags", "Area", ondelete="set null")
    hint = fields.Char("A line that helps")
    user_id = fields.Many2one("res.users", "Usually done by", domain=[("share", "=", False)], ondelete="set null",
                              help="Empty: whoever is responsible for the event gets it first.")

    _days_positive = models.Constraint(
        "CHECK(days >= 0 AND days <= 1000)", "Give the number of days as 0 or more, and choose if they are before or after the event.")

    @api.depends("days", "side")
    def _compute_offset(self):
        for line in self:
            line.offset = line.days if line.side == "after" else -line.days

    def write(self, vals):
        if vals.get("checklist_id"):  # a line never moves onto a list that you couldn't change yourself, like one of another company
            self.env["event.plan.checklist"].browse(vals["checklist_id"]).check_access("write")
        return super().write(vals)


class EventPlanChecklistMoment(models.Model):
    _name = "event.plan.checklist.moment"
    _description = "Line of the day on a checklist"
    _order = "rank, id"

    checklist_id = fields.Many2one("event.plan.checklist", required=True, index=True, ondelete="cascade")
    name = fields.Char("What happens", required=True, copy=True)
    minutes = fields.Integer("Time", required=True, help="Hours and minutes, for example 1:30.")
    side = fields.Selection([
        ("before_start", "before the start"), ("after_start", "after the start"), ("before_end", "before the end"), ("after_end", "after the end"),
    ], "Counted", default="after_start", required=True)
    rank = fields.Integer(compute="_compute_rank", store=True, help="Only used to put the lines in order.")
    lasts = fields.Integer("Lasts", help="Empty: until the next line.")
    who = fields.Char("Who", help="More than one? Separate the names with commas.")
    place = fields.Char("Where")
    note = fields.Char("Good to know")
    team_only = fields.Boolean("Only for the team", help="Crew and partners don't see this line on their page.")

    _minutes_positive = models.Constraint("CHECK(minutes >= 0 AND lasts >= 0)", "Times can't be below zero. Choose if they are before or after the event.")

    @api.depends("minutes", "side")
    def _compute_rank(self):
        """Lines that hang on the end come after all others. How long an event lasts is known only when a plan is made."""
        for line in self:
            before, end = line.side.startswith("before"), line.side.endswith("end")
            line.rank = (100000 if end else 0) + (-line.minutes if before else line.minutes)

    def write(self, vals):
        if vals.get("checklist_id"):  # a line never moves onto a list that you couldn't change yourself, like one of another company
            self.env["event.plan.checklist"].browse(vals["checklist_id"]).check_access("write")
        return super().write(vals)
