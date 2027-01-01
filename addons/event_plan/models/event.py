"""What an event of Odoo's Events app gets on top: its plan, partners, budget and the day by the minute. And the plan follows it when it moves."""

from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import format_date

from ..clock import local, moved, today_in, zone_of

PLANNER = "event.group_event_user"


class EventEvent(models.Model):
    _inherit = "event.event"

    plan_ids = fields.One2many("project.project", "event_id", "Plan", groups=PLANNER)
    plan_partner_ids = fields.One2many("event.plan.partner", "event_id", "Partners", groups=PLANNER)
    plan_cost_ids = fields.One2many("event.plan.cost", "event_id", "Budget", groups=PLANNER)
    plan_moment_ids = fields.One2many("event.plan.moment", "event_id", "The day", groups=PLANNER)
    plan_end_meant = fields.Datetime("End as it was meant", copy=False)  # like `meant` of a line: for a night without half past two
    plan_says = fields.Char("How the plan stands", compute="_compute_plan_says", groups=PLANNER)

    @api.depends("plan_ids.task_ids.state", "plan_ids.active")
    def _compute_plan_says(self):
        for event in self:
            tasks = event._plan_tasks()
            done = len(tasks.filtered("is_closed"))
            event.plan_says = self.env._("%(done)s of %(all)s done", done=done, all=len(tasks)) if event._plan() else False

    def _plan(self):
        """The project that holds the tasks of this event, or nothing."""
        self.ensure_one()
        return self.plan_ids.filtered("active")[:1]

    def _plan_tasks(self):
        """Its tasks, without sub-tasks: somebody may split up a task in Odoo's own form, and it still is one thing to do."""
        return self._plan().task_ids.filtered(lambda task: not task.parent_id)

    def action_open_plan(self):
        """The button on the event. Without a plan the page asks which list to start from."""
        self.ensure_one()
        self.check_access("write")
        return dict(self.env["ir.actions.actions"]._for_xml_id("event_plan.action_plan"), params={"event": self.id})

    # ---- the plan follows its event --------------------------------------------------------------------------------------------------

    @api.onchange("date_begin")
    def _onchange_date_begin_says_what_moves(self):
        """Say it before it is saved. The numbers come from the event as it is kept, not from what the page sent."""
        event = self._origin
        if not event or not self.date_begin or not self.env.user.has_group(PLANNER) or not event._plan():
            return None
        event.check_access("write")
        says = event._what_moves(self.date_begin)
        return {"warning": {"title": self.env._("The plan moves along"), "message": " ".join(says), "type": "dialog"}} if says else None

    def _open_dated_tasks(self):
        return self._plan().task_ids.filtered(lambda task: task.date_deadline and not task.is_closed)

    def _days_moved(self, begin):
        zone = zone_of(self)
        return (local(begin, zone).date() - local(self.date_begin, zone).date()).days

    def _what_moves(self, begin):
        """In whole sentences: what happens to the plan if this event starts at another time."""
        text, zone, days = self.env._, zone_of(self), self._days_moved(begin)
        if begin == self.date_begin:
            return []
        says, tasks = [], self._open_dated_tasks()
        if days and tasks:
            if abs(days) == 1:
                by = text("one day later") if days > 0 else text("one day earlier")
            else:
                by = text("%s days later", days) if days > 0 else text("%s days earlier", -days)
            says.append(text("One open task moves: %s.", by) if len(tasks) == 1 else text("%(count)s open tasks move: %(by)s.", count=len(tasks), by=by))
            if self._plan_tasks().filtered("is_closed"):
                says.append(text("What is done stays as it is."))
            today = today_in(zone)
            late = sum(local(moved(task.date_deadline, zone, timedelta(days=days)), zone).date() < today for task in tasks)
            late_now = sum(local(task.date_deadline, zone).date() < today for task in tasks)
            if late > late_now:
                says.append(text("One of them should have been done before today.") if late == 1 else
                            text("%s of them should have been done before today.", late))
        if self.plan_moment_ids:
            says.append(text("The timeline of the day moves along."))
        agreed = len(self.plan_partner_ids.filtered(lambda partner: partner.state == "agreed"))
        if days and agreed:
            says.append(text("One partner agreed to the old day: call them.") if agreed == 1 else text("%s partners agreed to the old day: call them.", agreed))
        return says

    def _plan_follows(self, begin_before, zone_before):
        """Everything that is still open keeps its distance to the event, and so does the timeline. What is done stays.

        Another time zone counts as well: five in the afternoon in Chicago is already the next day in Berlin.
        """
        self.ensure_one()
        zone = zone_of(self)
        by = local(self.date_begin, zone) - local(begin_before, zone_before)
        days = local(self.date_begin, zone).date() - local(begin_before, zone_before).date()
        quiet = {"mail_auto_subscribe_no_notify": True, "mail_notrack": True}
        tasks = self._open_dated_tasks().with_context(**quiet) if days or zone != zone_before else self.env["project.task"]
        for task in tasks:
            task.date_deadline = moved(task.date_deadline, zone_before, days, zone)
        for moment in self.plan_moment_ids:
            moment.write(moment._at(moment._on_the_clock(zone_before) + by, zone))
        if tasks and days:
            day = format_date(self.env, local(self.date_begin, zone).date(), date_format="EEEE, MMMM d, y")
            self._plan().message_post(body=self.env._("The event moved to %(day)s, and %(count)s open tasks with it.", day=day, count=len(tasks)))

    def write(self, vals):
        before = {event: (event.date_begin, zone_of(event)) for event in self} if "date_begin" in vals or "date_tz" in vals else {}
        names = {event: event.name for event in self} if "name" in vals else {}
        if "date_end" in vals and "plan_end_meant" not in vals:
            vals = dict(vals, plan_end_meant=False)
        result = super().write(vals)
        for event, (begin, zone) in before.items():
            if begin and (event.date_begin, zone_of(event)) != (begin, zone):
                event.sudo()._plan_follows(begin, zone)
        for event, name in names.items():
            # Whoever has a task reads this name on it. A name that somebody gave the project by hand stays.
            event.sudo().with_context(active_test=False).plan_ids.filtered(lambda plan: plan.name == name).name = event.name
        if "company_id" in vals:
            for event in self.sudo().with_context(active_test=False):
                event.plan_ids.company_id = event.company_id  # left behind, nobody in the new company could see the plan or make another one
        if "active" in vals:
            self.sudo()._plan_shares_the_archive(vals["active"])
        return result

    def _plan_shares_the_archive(self, active):
        """An event in the archive has no open tasks on anybody's list. When it comes back, they do too."""
        for event in self.with_context(active_test=False):
            plan = event.plan_ids.filtered("active")
            if active and not plan:
                event.plan_ids.sorted("id")[-1:].action_unarchive()
            elif not active:
                plan.action_archive()

    def unlink(self):
        """Partners, budget and timeline go with the event. The tasks stay, in the archive: somebody may have written things down there."""
        plans = self.sudo().with_context(active_test=False).plan_ids
        for plan in plans:
            plan.message_post(body=self.env._("The event \"%s\" was deleted. Its plan is in the archive.", plan.event_id.name))
        result = super().unlink()
        plans.filtered("active").action_archive()
        return result


class ProjectProject(models.Model):
    _inherit = "project.project"

    event_id = fields.Many2one("event.event", "Plan of the event", index=True, copy=False, ondelete="set null")

    _one_plan_for_an_event = models.UniqueIndex("(event_id) WHERE event_id IS NOT NULL AND active IS TRUE", "This event already has a plan.")

    @api.constrains("event_id", "company_id")
    def _check_event_company(self):
        for project in self.sudo():
            if project.event_id.company_id and project.company_id and project.event_id.company_id != project.company_id:
                raise ValidationError(self.env._("The event and its plan have to belong to the same company."))

    def _check_may_tie(self):
        """Whoever runs events gets to see the tasks of this project. So only somebody who may change the event ties the two together."""
        events = self.env["event.event"].browse(self.sudo().event_id.ids)
        if events and not self.env.su:
            if not self.env.user.has_group(PLANNER):
                raise AccessError(self.env._("Only people who run events can make the plan of one."))
            events.check_access("write")

    @api.model_create_multi
    def create(self, vals_list):
        """Asked here and not in a constraint: on the way through Odoo's own code the question would come from the system, which may do everything."""
        projects = super().create(vals_list)
        projects.with_env(self.env)._check_may_tie()
        return projects

    def write(self, vals):
        result = super().write(vals)
        if vals.get("event_id"):
            self._check_may_tie()
        return result
