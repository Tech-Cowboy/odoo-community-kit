from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ResUsers(models.Model):
    _inherit = "res.users"

    @api.model
    def _timebar_everybody(self):
        """Everybody a task can be given to has a row, also with nothing in it."""
        return self.search([("share", "=", False), ("company_ids", "in", self.env.companies.ids)]).ids


class ProjectProject(models.Model):
    _inherit = "project.project"

    @api.model
    def _timebar_everybody(self):
        """Also projects without dates: drag over the row to give them some."""
        return self.search([("is_template", "=", False)]).ids

    def _timebar_about(self):
        return {project.id: {
            "sub": project.user_id.name or _("No manager yet"),
            "picture": f"/web/image/res.users/{project.user_id.id}/avatar_128" if project.user_id else False,
        } for project in self}

    @api.model
    def _timebar_extras(self, name, ids, start, stop):
        """A thin bar below each project: from its first open task to its last deadline."""
        if name != "id":
            return super()._timebar_extras(name, ids, start, stop)
        found = self.env["project.task"]._read_group(
            [("project_id", "in", ids), ("state", "not in", ["1_done", "1_canceled"]), ("date_deadline", "!=", False)],
            ["project_id"], ["timebar_start:min", "date_deadline:min", "date_deadline:max", "__count"])
        return [{
            "key": project.id, "start": min(filter(None, (begin, first))) - timedelta(hours=1), "stop": last, "color": 0,
            "name": _("%s open tasks", count) if count > 1 else _("1 open task"), "model": "project.project", "id": project.id,
        } for project, begin, first, last, count in found]


class ProjectTask(models.Model):
    _inherit = "project.task"

    timebar_start = fields.Datetime("Planned start", compute="_compute_timebar_start", store=True, readonly=False, copy=False, tracking=True)

    @api.depends("date_deadline")
    def _compute_timebar_start(self):
        """No start without a deadline, and none after it."""
        for task in self:
            if not task.date_deadline or (task.timebar_start and task.timebar_start > task.date_deadline):
                task.timebar_start = False

    @api.constrains("timebar_start", "date_deadline")
    def _check_timebar_start(self):
        for task in self:
            if task.timebar_start and task.date_deadline and task.timebar_start > task.date_deadline:
                raise ValidationError(_("The planned start is after the deadline. Choose an earlier start or a later deadline."))
