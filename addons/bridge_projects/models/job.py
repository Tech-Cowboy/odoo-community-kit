from odoo import api, fields, models


class Job(models.Model):
    _inherit = "staff.bridge.job"

    kind = fields.Selection(
        selection_add=[("project", "Project"), ("task", "Task"), ("task_gone", "Deleted task"), ("note", "Note")],
        ondelete={"project": "cascade", "task": "cascade", "task_gone": "cascade", "note": "cascade"})

    @api.model
    def _hook_kinds(self):
        return {**super()._hook_kinds(), "project.project": "project", "project.task": "task"}

    @api.model
    def _hook_jobs(self, model):
        return super()._hook_jobs(model) + (["note"] if model == "mail.message" else [])

    def _work(self):
        # Odoo keeps emails from scheduled jobs for up to an hour. Somebody who was just given a task should hear about it right away.
        context = {"from_bridge": True, "mail_notify_force_send": True}
        projects, tasks = (self.env[model].sudo().with_context(**context) for model in ("project.project", "project.task"))
        into = self.direction == "in"
        if self.kind == "project":
            return projects._bridge_in(self.number) if into else projects._bridge_out(self.number)
        if self.kind == "task":
            return tasks._bridge_in(self.number) if into else tasks._bridge_out(self.number)
        if self.kind == "task_gone":
            return tasks._bridge_delete_there(self.number)
        if self.kind == "note":
            return tasks._bridge_note_in(self.number) if into else tasks._bridge_note_out(self.number)
        return super()._work()

    @api.model
    def _comparisons(self):
        projects, tasks = self.env["project.project"].sudo(), self.env["project.task"].sudo()
        return {**super()._comparisons(), "Projects": lambda: projects._bridge_compare() + tasks._bridge_compare()}
