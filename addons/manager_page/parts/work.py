"""Tasks from Odoo's Project, and what is broken, from Maintenance. With the package Easy Repairs, its own steps are used."""
from datetime import timedelta

from odoo import Command, _, fields, models

WORKERS = "project.group_project_user"


class Tasks(models.AbstractModel):
    """What late tasks and tasks without anybody have in common."""

    _name = "manager.tasks"
    _description = "Buttons for tasks"
    _inherit = "manager.words"

    def _open_tasks(self):
        return [("is_closed", "=", False), ("has_template_ancestor", "=", False), ("has_project_template", "=", False)]

    def _button_give(self, task):
        return {"name": "give", "label": _("Give to somebody"), "ask": "who", "head": _("Who does it?"), "help": task.name, "many": _("Given to %(who)s: %(count)s tasks.")}

    def _people(self, task):
        return self._users(WORKERS, self._busy, task.company_id)

    def _busy(self, users):
        """How many open tasks each of them has, of those that whoever asks may see."""
        found = self.env["project.task"]._read_group(
            [("user_ids", "in", users.ids), ("project_id", "!=", False), *self._open_tasks()], ["user_ids"], ["__count"])
        return {user: _("1 open task") if count == 1 else _("%s open tasks", count) for user, count in found}

    def _do_give(self, task, user):
        before = {"user": user, "followers": self._hand_over(task, {"user_ids": [Command.link(user)]})}
        return _("%(who)s has it now: %(what)s.", who=self.env["res.users"].browse(user).name, what=task.name), before

    def _undo_give(self, task, before):
        user = task.user_ids.filtered(lambda one: one.id == before["user"])
        task.user_ids = [Command.unlink(user.id)]
        return self._off_again(task, user, before["followers"])

    def _now(self, task):
        return _("Done") if task.is_closed else _("%s has it now", task.user_ids[0].name) if task.user_ids else ""


class LateTasks(models.AbstractModel):
    _name = "manager.part.late_tasks"
    _inherit = ["manager.tasks", "manager.part"]
    _description = "Tasks that are late"
    _waits_in, _area, _urgent, _icon, _first = "project.task", "manager_page.area_work", 20, "event_busy", "date_deadline, id"

    def _title(self):
        return _("Tasks that are late")

    def _waiting(self):
        return [("date_deadline", "<", fields.Datetime.now()), *self._open_tasks()]

    def _row(self, task):
        return {"title": task.name, "day": str(self._day_of(task.date_deadline)), "late": self._late(task.date_deadline),
                "text": ". ".join(filter(None, [task.project_id.name or "", ", ".join(task.user_ids.mapped("name")) or _("Nobody has it")]))}

    def _buttons(self, task):
        done = {"name": "done", "label": _("Done"), "many": _("Done: %(count)s tasks.")}
        if task.recurring_task:
            del done["many"]
            done.update(ask="sure", head=_("Is it done?"), help=_("It repeats, so the next one is made at once."))
        return [{"name": "tomorrow", "label": _("Tomorrow"), "many": _("For tomorrow now: %(count)s tasks.")}, done if task.user_ids else self._button_give(task)]

    def _do_tomorrow(self, task, given):
        before = task.date_deadline
        task.date_deadline = self._tomorrow(before)
        return _("“%s” is for tomorrow now.", task.name), before

    def _undo_tomorrow(self, task, before):
        task.date_deadline = before

    def _do_done(self, task, given):
        """No Undo for one that repeats: the next one is there already."""
        before, say = task.state, _("Done: %s.", task.name)
        task.state = "1_done"
        return say if task.recurring_task else (say, before)

    def _undo_done(self, task, before):
        """If it was waiting for other tasks, those may be done by now. Odoo looks at them when it's in progress again."""
        task.state = "01_in_progress" if before == "04_waiting_normal" else before

    def _now(self, task):
        return super()._now(task) if task.is_closed else _("Moved to %s", self._day(task.date_deadline)) if task.date_deadline else ""


class FreeTasks(models.AbstractModel):
    _name = "manager.part.free_tasks"
    _inherit = ["manager.tasks", "manager.part"]
    _description = "Tasks that nobody has"
    _waits_in, _area, _urgent, _icon, _first = "project.task", "manager_page.area_work", 30, "assignment_ind", "priority desc, date_deadline, id"

    def _title(self):
        return _("Tasks that nobody has")

    def _waiting(self):
        """Those that are late as well are in the list above already."""
        return [("user_ids", "=", False), ("project_id", "!=", False), *self._open_tasks(),
                "|", ("date_deadline", "=", False), ("date_deadline", ">=", fields.Datetime.now())]

    def _row(self, task):
        return {"title": task.name, **({"day": str(self._day_of(task.date_deadline))} if task.date_deadline else {}),
                "text": ". ".join(filter(None, [task.project_id.name, _("Due %s", self._day(task.date_deadline)) if task.date_deadline else ""]))}

    def _buttons(self, task):
        return [self._button_give(task), {"name": "take", "label": _("I'll take it"), "many": _("Yours now: %(count)s tasks.")}]

    def _do_take(self, task, given):
        return _("It's yours now: %s.", task.name), self._do_give(task, self.env.uid)[1]

    def _undo_take(self, task, before):
        return self._undo_give(task, before)


class Repairs(models.AbstractModel):
    _name = "manager.part.repairs"
    _inherit = "manager.part"
    _description = "Broken equipment"
    _waits_in, _area, _urgent, _icon, _first = "maintenance.request", "manager_page.area_work", 10, "build", "priority desc, create_date, id"

    def _title(self):
        return _("Broken, and nobody is on it")

    def _waiting(self):
        """Regular care that is planned for later doesn't wait yet."""
        return [("state", "in", ("normal", "changes_requested", "approved")), ("user_ids", "=", False),
                "|", ("schedule_date", "=", False), ("schedule_date", "<", self._moment(self._today() + timedelta(days=7)))]

    def _row(self, repair):
        easy = "about" in repair._fields  # the package Easy Repairs is there: it knows who reported it, and where the machine is
        machine, who = repair.equipment_id, repair.reporter_id if easy else repair.create_uid
        where = self._join(machine.name or (repair.about if easy else ""), machine.place if easy and "place" in machine._fields else "")
        said = _("%(who)s reported it %(day)s", who=who.name, day=self._ago(repair.create_date))
        return {"title": repair.name, "day": str(self._day_of(repair.create_date)), "text": f"{where}. {said}" if where else said,
                "late": _("Can't wait") if repair.priority == "3" else ""}

    def _buttons(self, repair):
        works = {"name": "works", "label": _("It works again")}
        if self._repeats(repair):
            works.update(ask="sure", head=_("Is it done?"), help=_("It repeats, so the next one is planned at once."))
        return [{"name": "give", "label": _("Give to somebody"), "ask": "who", "head": _("Who repairs it?"), "help": repair.name, "many": _("Given to %(who)s: %(count)s repairs.")}, works]

    def _repeats(self, repair):
        """Regular care. As soon as one is done, Odoo plans the next."""
        return repair.maintenance_type == "preventive" and repair.recurring_maintenance

    def _people(self, repair):
        """The team of this machine. Without a team: everybody who works here."""
        team = repair.maintenance_team_id.member_ids
        rows = self._users("base.group_user", self._busy, repair.company_id)
        return [row for row in rows if row["id"] in team.ids] if team else rows

    def _busy(self, users):
        found = self.env["maintenance.request"]._read_group(
            [("user_ids", "in", users.ids), ("state", "not in", ("done", "cancelled"))], ["user_ids"], ["__count"])
        return {user: _("1 repair") if count == 1 else _("%s repairs", count) for user, count in found}

    def _do_give(self, repair, user):
        before = {"user": user, "followers": self._hand_over(repair, {"user_ids": [Command.link(user)]})}
        return _("%(who)s takes care of it: %(what)s.", who=self.env["res.users"].browse(user).name, what=repair.name), before

    def _undo_give(self, repair, before):
        """Only Easy Repairs has told them. Odoo's own Maintenance does it without a word."""
        user = repair.user_ids.filtered(lambda one: one.id == before["user"])
        repair.user_ids = [Command.unlink(user.id)]
        return self._off_again(repair, user, before["followers"], told="told_ids" in repair._fields and user in repair.told_ids)

    def _do_works(self, repair, given):
        """No Undo for one that repeats: the next one is there already."""
        before, say = {"state": repair.state, "stage_id": repair.stage_id.id}, _("Good. “%s” is done.", repair.name)
        followers = repair.message_partner_ids
        if hasattr(repair, "easy_done"):
            repair.easy_done()
        else:
            repair.state = "done"
        before["followers"] = (repair.message_partner_ids - followers).ids
        return say if self._repeats(repair) else (say, before)

    def _undo_works(self, repair, before):
        """Easy Repairs has moved it to another column and written down who finished it. Nobody had it before."""
        repair.write({"state": before["state"], "stage_id": before["stage_id"], "user_ids": [Command.clear()]})
        repair.message_unsubscribe(before["followers"])

    def _now(self, repair):
        return _("Done") if repair.state == "done" else _("%s takes care of it", repair.user_ids[0].name) if repair.user_ids else super()._now(repair)
