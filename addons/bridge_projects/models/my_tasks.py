"""The start page of the crew: everything that was given to me in one list, with a big circle to tick.

Being on a task is enough for this page. Nobody needs rights in Project to tick off their own work."""
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

DONE_DAYS = 7  # how long a finished task can still be found and taken back
NOTES = 30  # of the newest ones
SHOWN = {"name", "description", "project_id", "stage_id", "state", "priority", "date_deadline", "active", "user_ids"}


class ProjectTask(models.Model):
    _inherit = "project.task"

    before_done = fields.Json(copy=False)  # stage and state before the circle was ticked, to go back to

    # ------------------------------------------------------------ what the page shows
    @api.model
    def my_tasks(self):
        """What is open, the soonest first, and what was finished lately. The page sorts it into days: only the browser knows which day it is for me."""
        mine = [("user_ids", "in", self.env.uid), ("is_template", "=", False)]
        since = fields.Datetime.now() - timedelta(days=DONE_DAYS)
        return {
            "open": self.search([*mine, ("state", "not in", ["1_done", "1_canceled"])], order="date_deadline, priority desc, id")._my_rows(),
            "done": self.search([*mine, ("state", "=", "1_done"), ("write_date", ">=", since)], order="write_date desc, id desc")._my_rows(),
        }

    def _my_rows(self):
        notes = dict(self.env["mail.message"].sudo()._read_group([
            ("model", "=", self._name), ("res_id", "in", self.ids), ("message_type", "=", "comment"),
            # What others wrote: that is what there is to read.
            "|", ("author_id", "=", False), ("author_id", "!=", self.env.user.partner_id.id)], ["res_id"], ["__count"]))
        return [{
            "id": task.id,
            "name": task.name,
            "project": task.project_id.name or "",
            "part_of": task.parent_id.name or "",
            "deadline": fields.Datetime.to_string(task.date_deadline) or False,
            "done": task.state == "1_done",
            "waiting": task.state == "04_waiting_normal",
            "important": int(task.priority or 0) > 0,
            "notes": notes.get(task.id, 0),
            "others": ", ".join(filter(None, [*(task.user_ids - self.env.user).mapped("name"), task.bridge_also])),
        } for task in self.sudo()]  # names of projects and people: just that, also for those who may not open them

    def _mine(self):
        """This task, for whoever is on it."""
        self.ensure_one()
        if self.env.user not in self.sudo().user_ids:
            raise AccessError(_("This task is not on your list any more. Somebody gave it to somebody else."))
        return self.sudo()

    def my_details(self):
        """What is behind a task: the description and the notes."""
        task = self._mine()
        notes = self.env["mail.message"].sudo().search(
            [("model", "=", self._name), ("res_id", "=", task.id), ("message_type", "=", "comment")], order="id desc", limit=NOTES)
        return {
            "text": task.description or "",
            "stage": task.stage_id.name or "",
            "notes": [{
                "id": note.id, "who": note.author_id.name or note.email_from or "", "mine": note.author_id == self.env.user.partner_id,
                "when": fields.Datetime.to_string(note.date), "text": note.body,
            } for note in notes],
        }

    # ------------------------------------------------------------ what the page does
    def my_tick(self, done):
        """Done, or not done after all. Says what is wanted and not just "the other way round", so that a second tap by a shaky thumb does no harm."""
        task = self._mine()
        if done == (task.state == "1_done"):
            return task._my_rows()[0]
        stages = task.project_id.type_ids
        if done:
            values = {"state": "1_done", "before_done": {"stage": task.stage_id.id, "state": task.state}}
            name = self.env["ir.config_parameter"].sudo().get_str("bridge_projects.done").strip().lower()
            stage = stages.filtered(lambda stage: name and stage.name.strip().lower() == name)[:1]
        else:
            before = task.before_done or {}
            values = {"state": before.get("state") or "01_in_progress", "before_done": False}
            stage = stages.filtered(lambda stage: stage.id == before.get("stage"))
        if stage:
            values["stage_id"] = stage.id
        task.write(values)
        if task.project_id.bridge_linked:  # over there, the bridge wrote it. This says who it was.
            task.message_post(body=_("Done") if done else _("Not done after all"), message_type="comment", subtype_xmlid="mail.mt_note")
        return task._my_rows()[0]

    def my_note(self, text):
        task = self._mine()
        if text and text.strip():
            task.message_post(body=text.strip(), message_type="comment", subtype_xmlid="mail.mt_note")
        return self.my_details()

    # ------------------------------------------------------------ open pages hear about it
    def _message_post_after_hook(self, message):
        result = super()._message_post_after_hook(message)
        if message.message_type == "comment":
            self.sudo().user_ids._my_tasks_changed()
        return result

    @api.model_create_multi
    def create(self, vals_list):
        tasks = super().create(vals_list)
        tasks.sudo().user_ids._my_tasks_changed()
        return tasks

    def write(self, vals):
        shown = SHOWN & set(vals)
        before = self.sudo().user_ids if "user_ids" in vals else self.env["res.users"]
        result = super().write(vals)
        if shown:
            (before | self.sudo().user_ids)._my_tasks_changed()
        return result

    def unlink(self):
        users = self.sudo().user_ids
        result = super().unlink()
        users._my_tasks_changed()
        return result


class ResUsers(models.Model):
    _inherit = "res.users"

    starts_on_tasks = fields.Boolean("Starts on My tasks", compute="_compute_starts_on_tasks", inverse="_inverse_starts_on_tasks",
                                     help="After logging in, this person lands on their own list of tasks")

    @api.depends("action_id")
    def _compute_starts_on_tasks(self):
        page = self.env.ref("bridge_projects.action_my_tasks")
        for user in self:
            user.starts_on_tasks = user.action_id.id == page.id

    def _inverse_starts_on_tasks(self):
        page = self.env.ref("bridge_projects.action_my_tasks")
        for user in self:
            if user.starts_on_tasks:
                user.action_id = page.id
            elif user.action_id.id == page.id:  # any other start page is left alone
                user.action_id = False

    def _my_tasks_changed(self):
        for user in self.filtered(lambda user: not user.share):
            user._bus_send("bridge_projects/my_tasks", {})
