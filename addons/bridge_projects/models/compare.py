"""What comes along when a project is linked, and the safety net, every hour and by hand: read both sides, and queue whatever is different."""
from datetime import timedelta

from odoo import _, api, fields, models

CLOSED = ["1_done", "1_canceled"]
DAYS = 30  # finished tasks are looked at for this long
MANY = 20  # tasks missing at once: more than anybody deletes by hand
PORTION = 50  # tasks in one go when a project is linked. Odoo stops what takes longer than two minutes, and then all of it would start again.


class ProjectProject(models.Model):
    _inherit = "project.project"

    @api.model
    def _bridge_compare(self):
        """Projects with the tag, and their stages. Returns how many are different."""
        self.env["res.users"]._bridge_match()
        self.env["project.task"]._bridge_start(again=True)
        ours = {project.bridge_number: project for project in self.with_context(active_test=False).search([("bridge_linked", "=", True)])}
        tags = self._bridge_tag()
        rows = {row["id"]: row for row in self._bridge_rows([("tag_ids", "in", tags)])} if tags else {}
        stages = self.env["project.task.type"]._bridge_rows(list(ours)) if ours else []
        different = [number for number in ours if number not in rows]  # the tag was taken off, or the project deleted
        for number, row in rows.items():
            project = ours.get(number)
            if not project:
                different += [number] if row["active"] else []
                continue
            agreed = project.bridge_agreed or {}
            here = (agreed.get("here"), agreed.get("there"))
            if project.bridge_to_come or here != (project._bridge_ours(), row["values"]) or project.bridge_stages != self._bridge_stage_list(stages, number):
                different.append(number)
        for number in different:
            self.env["staff.bridge.job"]._add_work("in", "project", number, once=True)
        return len(different)


class ProjectTask(models.Model):
    _inherit = "project.task"

    @api.model
    def _bridge_current(self):
        """What is worth looking at: open tasks, and those that were changed lately."""
        return ["|", ("state", "not in", CLOSED), ("write_date", ">=", str(fields.Datetime.now() - timedelta(days=DAYS)))]

    @api.model
    def _bridge_to_come(self, project):
        """The numbers of all that, for a project that was just linked: parents before their subtasks."""
        domain = [("project_id", "=", project.bridge_number), ("is_template", "=", False), *self._bridge_current()]
        rows = self._bridge_ask("search_read", domain=domain, fields=["parent_id"], context={"active_test": False}, order="id")
        parents = {row["id"]: row["parent_id"] and row["parent_id"][0] for row in rows}

        def depth(number):
            return 1 + depth(parents[number]) if parents[number] in parents else 0

        return sorted(parents, key=lambda number: (depth(number), number))

    @api.model
    def _bridge_fetch(self, project):
        """Bring the next portion of them, with the notes. Nobody gets an email about it. Says how far it is."""
        jobs, quiet = self.env["staff.bridge.job"], self.with_context(mail_auto_subscribe_no_notify=True)
        numbers = project.bridge_to_come or []
        now, later = numbers[:PORTION], numbers[PORTION:]
        rows = {row["id"]: row for row in self._bridge_rows([("id", "in", now)])}
        for number in filter(rows.get, now):
            try:
                with self.env.cr.savepoint():
                    quiet._bridge_take(rows[number])
            except Exception:  # one bad task must not keep the others out. It gets a job of its own, which says what is wrong.
                jobs._add_work("in", "task", number)
        self._bridge_fetch_notes(self._bridge_find(now))
        project.bridge_to_come = later
        if later:
            jobs._add_work("in", "project", project.bridge_number)
            return f"{len(later)} more tasks are on their way"
        for task in self.search([("project_id", "=", project.id), ("bridge_number", "in", [0, False]), ("is_template", "=", False)]):
            jobs._add_work("out", "task", task.id)  # made here while the tag was off
        return f"{self.search_count([('project_id', '=', project.id), ('bridge_number', '>', 0)])} tasks are here"

    @api.model
    def _bridge_compare(self):
        """Tasks of all linked projects, and the notes at them. Returns how many are different."""
        jobs, projects = self.env["staff.bridge.job"], self.env["project.project"].with_context(active_test=False).search([("bridge_linked", "=", True)])
        projects = projects.filtered(lambda project: not project.bridge_to_come)  # the others are being brought here right now
        if not projects:
            return 0
        tasks = self.with_context(active_test=False).search([("project_id", "in", projects.ids), ("is_template", "=", False), *self._bridge_current()])
        ours = {task.bridge_number: task for task in tasks if task.bridge_number and task.bridge_agreed}
        rows = {row["id"]: row for row in self._bridge_rows(
            ["|", ("id", "in", list(ours)), "&", ("project_id", "in", projects.mapped("bridge_number")), *self._bridge_current()])}
        missing = ours.keys() - rows.keys()
        if len(missing) > MANY:
            text = _("%s tasks are missing in Enterprise at once. They are kept here. Check what the bridge user may see.", len(missing))
            if not jobs.search_count([("kind", "=", "task"), ("result", "=", text)], limit=1):
                jobs.create({"direction": "in", "kind": "task", "number": 0, "contact": 0, "state": "failed", "result": text})
            missing = set()
        into = set(missing)
        known = set(self._bridge_find(rows).mapped("bridge_number"))  # also finished long ago, or moved away
        for number, row in rows.items():
            task = ours.get(number)
            if task:
                agreed = task.bridge_agreed
                if (agreed.get("here"), agreed.get("there")) != (task._bridge_ours(), row["values"]) or task.bridge_repeats != row["repeats"]:
                    into.add(number)
            elif row["values"]["active"] and number not in known:
                into.add(number)
        out = [task.id for task in tasks if task.active and not task.bridge_number]
        for number in into:
            jobs._add_work("in", "task", number, once=True)
        for number in out:
            jobs._add_work("out", "task", number, once=True)
        return len(into) + len(out) + self._bridge_compare_notes()
