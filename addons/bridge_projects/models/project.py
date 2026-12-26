"""Which projects travel is chosen in Enterprise, with a tag on the project. A project with the tag shows up here with its stages, and its tasks go
both ways (see task.py). Take the tag off, and everything here stays as it is, but nothing goes back and forth any more."""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .meet import tidy

TOLD = {"name", "description", "date_start", "date", "active"}


class ProjectProject(models.Model):
    _name = "project.project"
    _inherit = ["project.project", "bridge.twin"]

    bridge_linked = fields.Boolean("Linked to Enterprise", copy=False, readonly=True, index=True)
    bridge_to_come = fields.Json(copy=False, groups="base.group_system")  # just linked: the numbers of the tasks that are still on their way

    def write(self, vals):
        told = TOLD & set(vals)
        result = super().write(vals)
        if told and not self.env.context.get("from_bridge"):
            for project in self.sudo().filtered("bridge_linked"):
                self.env["staff.bridge.job"].sudo()._add_work("out", "project", project.id)
        return result

    @api.ondelete(at_uninstall=False)
    def _keep_linked(self):
        for project in self.sudo().filtered("bridge_linked"):
            raise UserError(_("%s is linked to Enterprise, and would come back. Take the tag off the project there first, or archive it.", project.name))

    # ------------------------------------------------------------ how a project looks, in the words of both sides
    def _bridge_ours(self):
        return {"name": self.name, "text": tidy(self.description), "start": str(self.date_start or ""), "deadline": str(self.date or ""), "active": self.active}

    @api.model
    def _bridge_tag(self):
        """The tag that says: this project is for the crew. Upper and lower case don't matter."""
        name = self.env["ir.config_parameter"].sudo().get_str("bridge_projects.tag").strip() or "Crew"
        return self._bridge_ask("search", "project.tags", domain=[("name", "=ilike", name)])

    @api.model
    def _bridge_rows(self, domain):
        """Projects of Enterprise, each with what it looks like in our words."""
        names = ["name", "description", "date_start", "date", "active", "tag_ids", "user_id", "allowed_internal_user_ids", "privacy_visibility"]
        rows = self._bridge_ask("search_read", domain=[*domain, ("is_template", "=", False)], fields=names, context={"active_test": False}, order="id")
        for row in rows:
            row["values"] = {
                "name": row["name"], "text": tidy(row["description"]), "start": row["date_start"] or "", "deadline": row["date"] or "", "active": row["active"]}
        return rows

    @api.model
    def _bridge_there(self, number):
        rows = self._bridge_rows([("id", "=", number)])
        return rows and rows[0]["values"]

    def _bridge_fields(self, values, before):
        address = self.env["staff.bridge.enterprise"]._setting("url")
        return self._bridge_dates(values, tidy(values.get("text"), address))

    def _bridge_vals(self, values, before):
        address = self.env["ir.config_parameter"].sudo().get_str("staff_bridge.public_url")
        return self._bridge_dates(values, tidy(values.get("text"), address))

    @api.model
    def _bridge_dates(self, values, text):
        """A project has the same fields on both sides."""
        fields = {name: values[name] for name in ("name", "active") if name in values}
        fields.update({"description": text} if "text" in values else {})
        fields.update({"date_start": values["start"] or False, "date": values["deadline"] or False} if "start" in values else {})
        return fields

    # ------------------------------------------------------------ the two directions
    @api.model
    def _bridge_out(self, number):
        project = self.browse(number).exists()
        return self._bridge_in(project.bridge_number) if project.bridge_linked else "Not linked. Nothing to do"

    @api.model
    def _bridge_in(self, number):
        """Take a project in, keep it up to date, or let go of it."""
        rows, project, tasks = self._bridge_rows([("id", "=", number)]), self._bridge_find([number]), self.env["project.task"]
        if not rows:
            return project._bridge_lost() if project else "Not one of ours. Nothing to do"
        row = rows[0]
        if not set(row["tag_ids"]) & set(self._bridge_tag()):
            if not project.bridge_linked:
                return "Without the tag. Nothing to do"
            project.write({"bridge_linked": False, "bridge_to_come": False})
            return f"{project.name}. The tag was taken off: it stays here, but is no longer linked"
        self.env["res.users"]._bridge_match()
        stages = self.env["project.task.type"]._bridge_rows([number])
        if project.bridge_linked:
            said = project._bridge_meet(row["values"])
            project._bridge_stages_in(stages)
            if project.bridge_to_come:
                said = tasks._bridge_fetch(project)
            return f"{project.name}. {said}"
        if not row["active"]:
            return "Archived there. Nothing to do"
        if project:
            project.write({"bridge_linked": True})
            project._bridge_meet(row["values"])
        else:
            project = self._bridge_new(row)
        project._bridge_stages_in(stages)
        project.bridge_to_come = tasks._bridge_to_come(project)
        return f"{project.name}. Linked. {tasks._bridge_fetch(project)}"

    @api.model
    def _bridge_new(self, row):
        """The first time. Who may see it is taken over once. After that, each side has its own say in it."""
        people, _crew = self.env["res.users"]._bridge_people()
        team = [people[number].id for number in row["allowed_internal_user_ids"] if number in people]
        manager = people.get(row["user_id"] and row["user_id"][0])
        project = self.create({
            **self._bridge_fields(row["values"], {}),
            "bridge_number": row["id"], "bridge_linked": True, "type_ids": [], "user_id": manager.id if manager else False,
            "company_id": self.env["res.users"]._bridge_company().id,  # without one, Odoo shows it to everybody in every company
            "allowed_internal_user_ids": [(6, 0, team)],
            # Team members only stays team members only. Everything else is for everybody who works here, and never for customers.
            "privacy_visibility": "followers" if row["privacy_visibility"] in ("followers", "invited_users") else "employees",
        })
        project.bridge_agreed = {"here": project._bridge_ours(), "there": row["values"]}
        return project

    def _bridge_lost(self):
        """Deleted over there. Here it is only archived, as hours may be on it."""
        self._bridge_ask("read", ids=[self.bridge_number], fields=["id"])  # an error, and nothing else happens, if the bridge user just may not see it any more
        name = self.name
        self.write({"active": False, "bridge_linked": False, "bridge_number": 0, "bridge_agreed": False, "bridge_stages": False, "bridge_to_come": False})
        return f"{name}. Deleted there, archived here"
