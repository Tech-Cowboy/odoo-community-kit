"""Tasks of a linked project, both ways. What a task looks like to the other side is in task_words.py; who gets their way if both sides changed
something is in meet.py.

Repeating tasks: Odoo makes the next one when one is done. Only the side where the task was set to repeat does that, and the other side gets the
next one like any new task. So "repeats" itself never travels, and the two sides never both make one."""
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .twin import BridgeTwin

TOLD = {"name", "description", "project_id", "parent_id", "stage_id", "state", "priority", "timebar_start", "date_deadline", "active", "tag_ids", "user_ids"}
NOBODY = {"tags": [], "people": [], "crew": []}


class ProjectTask(models.Model):
    _name = "project.task"
    _inherit = ["project.task", "bridge.twin"]
    # A stage only holds in a project that has it, and changing the stage changes the state, unless both are written at the same time.
    # The state alone is written alone: writing the same stage again would make Enterprise ask the customer for a rating again.
    _along = {**BridgeTwin._along, "project": ("stage", "state"), "stage": ("state",)}

    bridge_repeats = fields.Boolean("Repeats in Enterprise", copy=False, readonly=True)
    bridge_also = fields.Char("Also in Enterprise", copy=False, readonly=True, help="People on this task who only have a login in Enterprise")
    # The same field as in "Timebar for Project", so with both there is still only one start.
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

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        """Together with "Timebar for Project" the start would show twice."""
        arch, view = super()._get_view(view_id, view_type, **options)
        for again in arch.xpath("//field[@name='timebar_start']")[1:] if view_type == "form" else []:
            again.getparent().remove(again)
        return arch, view

    # ------------------------------------------------------------ something changed here: tell Enterprise
    @api.model_create_multi
    def create(self, vals_list):
        tasks = super().create(vals_list)
        # Also while the bridge itself is at work: ticking off a repeating task makes the next one, and Enterprise doesn't have that yet.
        tasks.sudo().filtered(lambda task: not task.bridge_number)._bridge_tell()
        return tasks

    def write(self, vals):
        told, tasks = TOLD & set(vals), self.sudo()
        before = {task: task.project_id for task in tasks if task.bridge_number} if "project_id" in vals else {}
        if vals.get("recurring_task") and any(task.bridge_repeats for task in self.sudo()):
            raise UserError(_("This task repeats in Enterprise already. The next one is made there, and comes here by itself."))
        result = super().write(vals)
        if told and not self.env.context.get("from_bridge"):
            for task, project in before.items():
                if project.bridge_linked and not task.project_id.bridge_linked:
                    task._bridge_gone()  # out of what Enterprise may see
                if not project.bridge_linked or not task.project_id.bridge_linked:
                    task.write({"bridge_number": 0, "bridge_agreed": False})  # the two no longer belong together. If it comes back, it is a new one there.
            tasks._bridge_tell()
        return result

    def unlink(self):
        if not self.env.context.get("from_bridge"):
            self.sudo().filtered("project_id.bridge_linked")._bridge_gone()
        return super().unlink()

    def _bridge_tell(self):
        for task in self:
            if task.project_id.bridge_linked and not task.is_template:
                self.env["staff.bridge.job"].sudo()._add_work("out", "task", task.id)

    def _bridge_gone(self):
        for number in filter(None, self.mapped("bridge_number")):
            self.env["staff.bridge.job"].sudo()._add_work("out", "task_gone", number)

    @api.model
    def _task_message_auto_subscribe_notify(self, users_per_task):
        """Whoever has a login in Enterprise was told there. The others hear it from us, in Odoo's usual way."""
        if self.env.context.get("from_bridge"):
            users_per_task = {task: users.filtered(lambda user: not user.sudo().bridge_user) for task, users in users_per_task.items() if not task.is_closed}
        return super()._task_message_auto_subscribe_notify(users_per_task)

    # ------------------------------------------------------------ Community -> Enterprise
    @api.model
    def _bridge_out(self, number):
        task = self.browse(number).exists()
        if not task.project_id.bridge_linked:
            return "Deleted in the meantime" if not task else "Not in a linked project. Nothing to do"
        return self._bridge_in(task.bridge_number) if task.bridge_number else task._bridge_make()

    def _bridge_make(self):
        """Make this task in Enterprise."""
        self.ensure_one()
        if not self.active:
            return f"{self.name}. Archived, so it stays here"
        self._bridge_ready()
        self._bridge_lock()
        ours = self._bridge_ours()
        # If an earlier try broke off halfway, the task is there already. Then only its number is missing.
        me = self.env["staff.bridge.enterprise"]._me()
        same = [("name", "=", ours["name"]), ("project_id", "=", ours["project"]), ("create_uid", "=", me)]
        found = [number for number in self._bridge_ask("search", domain=same, context={"active_test": False}) if not self._bridge_find([number])]
        if found:
            self.write({"bridge_number": found[0], "bridge_agreed": {"here": {}, "there": self._bridge_there(found[0])}})
            return f"{self.name}. Was there already. {self._bridge_meet(self.bridge_agreed['there'])}"
        # Nobody named means nobody: without the empty list, Odoo would give the task to whoever makes it, and that is the bridge user.
        values = {"user_ids": [], **self._bridge_vals(ours, NOBODY)}
        number = self._bridge_ask("create", vals_list=[values], context={"mail_auto_subscribe_no_notify": True})[0]
        self.bridge_number = number
        self.bridge_agreed = {"here": ours, "there": self._bridge_after(ours)}
        return f"{self.name}. Made there"

    def _bridge_ready(self):
        """What a task points at has to be over there first."""
        if self.stage_id:
            self.stage_id._bridge_send(self.project_id)
        parent = self.parent_id
        if parent.active and not parent.bridge_number and parent.project_id.bridge_linked:
            parent._bridge_make()

    @api.model
    def _bridge_delete_there(self, number):
        """Deleted here, or moved to a project that is not linked. There it is only archived, as hours may be on it."""
        if not self._bridge_there(number):
            return "Not there any more"
        self._bridge_ask("write", ids=[number], vals={"active": False})
        return "Archived there"

    # ------------------------------------------------------------ Enterprise -> Community
    @api.model
    def _bridge_in(self, number):
        rows = self._bridge_rows([("id", "=", number)])
        if rows:
            return self._bridge_take(rows[0])
        task = self._bridge_find([number])
        return task._bridge_lost() if task else "Not one of ours. Nothing to do"

    @api.model
    def _bridge_take(self, row):
        """One task, the way it is over there right now."""
        task, values = self._bridge_find([row["id"]]), row["values"]
        project = self.env["project.project"]._bridge_find([values["project"]]) if values["project"] else self.env["project.project"]
        if not project.bridge_linked:
            if not task.bridge_agreed or not task.project_id.bridge_linked or task.project_id == project:
                return "Not in a linked project. Nothing to do"
            task.write({"active": False, "bridge_agreed": False})  # its number stays: if it is moved back, this one comes back too
            return f"{task.name}. Moved to another project there, archived here"
        if row["parent"] and not values["parent"]:  # a subtask can be faster than its parent
            if not self._bridge_find([row["parent"]]):
                self._bridge_in(row["parent"])
            values["parent"] = row["parent"] if self._bridge_find([row["parent"]]) else 0
        if not task:
            return self._bridge_new(row)
        task._bridge_ready()
        if row["repeats"] and task.recurring_task:
            task.recurring_task = False  # set to repeat on both sides. Enterprise goes on with it.
        about = {name: value for name, value in (("bridge_repeats", row["repeats"]), ("bridge_also", row["also"] or False)) if task[name] != value}
        if about:
            task.write(about)
        said = task._bridge_meet(values)  # first, so that a new name is the one that shows in the queue
        return f"{task.name}. {said}"

    @api.model
    def _bridge_new(self, row):
        values = row["values"]
        if not values["active"]:
            return "Archived there. Nothing to do"
        # Is it one of ours, on its way? The next one of a repeating task can look the same: Odoo makes that in the name of whoever ticked the last
        # one off, which was the bridge.
        same = [("bridge_number", "in", [0, False]), ("name", "=", values["name"]), ("project_id.bridge_number", "=", values["project"])]
        if self.search_count(same, limit=1) and row["made_by"] == self.env["staff.bridge.enterprise"]._me():
            return "Made here, and its number is still on the way. Nothing to do"
        task = self.create({
            "user_ids": [], **self._bridge_fields(values, NOBODY),
            "bridge_number": row["id"], "bridge_repeats": row["repeats"], "bridge_also": row["also"] or False})
        task.bridge_agreed = {"here": task._bridge_ours(), "there": values}
        return f"{task.name}. Added"

    def _bridge_lost(self):
        """Deleted over there. Here it is only archived, as hours may be on it."""
        self._bridge_ask("read", ids=[self.bridge_number], fields=["id"])  # an error, and nothing else happens, if the bridge user just may not see it any more
        self.write({"active": False, "bridge_number": 0, "bridge_agreed": False, "bridge_repeats": False})
        return f"{self.name}. Deleted there, archived here"

