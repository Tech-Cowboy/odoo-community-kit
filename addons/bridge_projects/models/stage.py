from odoo import api, fields, models


class ProjectTaskType(models.Model):
    """The stages of a linked project are arranged in Enterprise: their names, their order, which ones are folded. A stage that is made here is made
    there as well, as soon as a task is in it. Everybody's personal stages have an owner. They are nobody else's business and never travel."""
    _name = "project.task.type"
    _inherit = ["project.task.type", "bridge.twin"]

    @api.model
    def _bridge_rows(self, projects):
        """The stages of these projects in Enterprise."""
        return self._bridge_ask("search_read", domain=[("project_ids", "in", projects), ("user_id", "=", False)],
                                fields=["name", "sequence", "fold", "project_ids"], order="sequence, id")

    def _bridge_send(self, project):
        """Make sure that this stage exists over there, in this project."""
        self.ensure_one()
        if self.bridge_number in project._bridge_stage_numbers():
            return
        if self.bridge_number:
            self._bridge_ask("write", ids=[self.bridge_number], vals={"project_ids": [(4, project.bridge_number)]})
        else:
            same = [row["id"] for row in self._bridge_rows([project.bridge_number]) if row["name"] == self.name and not self._bridge_find([row["id"]])]
            values = {"name": self.name, "sequence": self.sequence, "fold": self.fold, "user_id": False, "project_ids": [(4, project.bridge_number)]}
            self.bridge_number = (same or self._bridge_ask("create", vals_list=[values]))[0]
        project._bridge_stages_in()


class ProjectProject(models.Model):
    _inherit = "project.project"

    bridge_stages = fields.Json(copy=False, groups="base.group_system")  # the stages as they were there when we last looked

    def _bridge_stage_numbers(self):
        return {number for number, *rest in self.bridge_stages or []}

    def _bridge_stage(self, number):
        """Our stage for a number of Enterprise, in this project."""
        find = self.env["project.task.type"]._bridge_find
        if self not in find([number]).project_ids:
            self._bridge_stages_in()  # new over there
        return find([number])

    @api.model
    def _bridge_stage_list(self, rows, number):
        """How we note them, to see later whether something changed."""
        return [[row["id"], row["name"], row["sequence"], row["fold"]] for row in rows if number in row["project_ids"]]

    def _bridge_stages_in(self, rows=None):
        """Arrange the stages of this project like in Enterprise."""
        self.ensure_one()
        stages = self.env["project.task.type"]
        rows = stages._bridge_rows([self.bridge_number]) if rows is None else rows
        for row in rows:
            values = {name: row[name] for name in ("name", "sequence", "fold")}
            stage = stages._bridge_find([row["id"]]) or self.type_ids.filtered(lambda stage: not stage.bridge_number and stage.name == row["name"])[:1]
            if not stage:
                stages.create({**values, "bridge_number": row["id"], "user_id": False, "project_ids": [(4, self.id)]})
                continue
            values = {name: value for name, value in {**values, "active": True, "bridge_number": row["id"]}.items() if stage[name] != value}
            if self not in stage.project_ids:
                values["project_ids"] = [(4, self.id)]
            if values:
                stage.write(values)
        self.bridge_stages = self._bridge_stage_list([{**row, "project_ids": [self.bridge_number]} for row in rows], self.bridge_number)
        # A stage that is gone there goes here too, once the last task has left it.
        for stage in self.type_ids.filtered(lambda stage: stage.bridge_number and stage.bridge_number not in self._bridge_stage_numbers()):
            if not self.env["project.task"].with_context(active_test=False).search_count([("project_id", "=", self.id), ("stage_id", "=", stage.id)], limit=1):
                stage.project_ids = [(3, self.id)]
