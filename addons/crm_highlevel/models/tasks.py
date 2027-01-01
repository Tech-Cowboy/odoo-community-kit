"""Follow-ups, both ways: a task at the contact there is an activity at the lead here. Done is done on both sides.

A task has a time of the day, an activity only a day. The day counts in the time zone of the account, and a time that is there stays."""
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from odoo import _, api, fields, models
from odoo.tools import html2plaintext, plaintext2html

from .api import HighLevelError
from .values import agree, changes, moment, plain

WATCHED = {"summary", "note", "date_deadline", "user_id", "active", "activity_type_id"}
NOON = time(12)  # a day that is set in Odoo. Noon is the same day everywhere in the country
NAMES = {"title": "title", "text": "body", "day": "dueDate", "done": "completed", "who": "assignedTo"}  # what we say, what HighLevel says


class Activity(models.Model):
    _inherit = "mail.activity"

    @api.model_create_multi
    def create(self, vals_list):
        todos = super().create(vals_list)
        todos._highlevel_tell()
        return todos

    def write(self, vals):
        result = super().write(vals)
        if WATCHED & vals.keys():
            self._highlevel_tell()
        return result

    def unlink(self):
        """Taken off here is taken off there. When the lead itself is deleted, its tasks there stay."""
        quiet = self.env.context.get("highlevel_quiet")
        twins = self.env["highlevel.twin"].sudo()._of("task", self.ids) if not quiet and "crm.lead" in self.mapped("res_model") else ()
        gone = [(twin.contact, twin.code, todo.summary or todo.activity_type_id.name) for twin in twins for todo in self.sudo() if todo.id == twin.number]
        result = super().unlink()
        for contact, code, name in gone:
            twins.filtered(lambda twin: twin.code == code).unlink()
            self.env["highlevel.trip"].sudo()._add("task_gone", code=f"{contact}/{code}", about=name)
        return result

    def _highlevel_tell(self):
        todos = self.sudo().filtered(lambda todo: todo.res_model == "crm.lead" and todo.res_id) if not self.env.context.get("highlevel_quiet") else ()
        for todo in todos:
            if lead := self.env["crm.lead"].browse(todo.res_id).exists()._highlevel_travels():
                self.env["highlevel.trip"].sudo()._add("task", todo, lead=lead)

    def _highlevel_ours(self):
        return {
            "title": self.summary or self.activity_type_id.name or _("Follow-up"), "text": html2plaintext(self.note or "", include_references=False).strip(),
            "day": fields.Date.to_string(self.date_deadline), "done": not self.active, "who": self.user_id.id}


class Account(models.Model):
    _inherit = "highlevel.account"

    def _zone(self):
        try:
            return ZoneInfo(self.zone or self.user_id.tz or "UTC")
        except (ZoneInfoNotFoundError, ValueError):
            return ZoneInfo("UTC")

    def _task_there(self, row):
        """A task in the words of values.py. "at" is its time of the day there."""
        due = moment(row.get("dueDate"))
        due = due.replace(tzinfo=timezone.utc).astimezone(self._zone()) if due else datetime.now(self._zone())
        return {
            "title": row.get("title") or "", "text": html2plaintext(row.get("body") or "", include_references=False).strip(), "day": due.date().isoformat(),
            "done": bool(row.get("completed")), "who": row.get("assignedTo") or "", "at": due.strftime("%H:%M")}

    def _due(self, day, at=None):
        """That day there, as the moment that HighLevel wants to have. Also on the two days a year when the clocks change."""
        local = datetime.combine(fields.Date.to_date(day), time.fromisoformat(at) if at else NOON, tzinfo=self._zone())
        return local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")

    # ------------------------------------------------------------ here -> there
    def _task_out(self, trip, api, again):
        todo = self.env["mail.activity"].browse(trip.number).exists()
        lead = self.env["crm.lead"].browse(todo.res_id if todo.res_model == "crm.lead" else 0).exists()
        if not lead or not lead._highlevel_travels():
            return _("Not needed any more")
        self._contact_there(lead, api)
        ours, twin = todo._highlevel_ours(), self.env["highlevel.twin"]._of("task", todo.ids)
        agreed = twin.agreed or {}
        send = [name for name in ours if name not in agreed or plain(name, ours[name]) != plain(name, agreed[name][1])]
        body = self._as_task(ours, send, agreed.get("at"))
        if not twin:
            if not todo.active:
                return _("Done before it got there")
            row = self._task_again(lead, ours, api) if again else None
            row = row or api.call("POST", f"/contacts/{lead.highlevel_contact}/tasks", {**body, "completed": False})["task"]
            twin = twin.create({"kind": "task", "number": todo.id, "code": row.get("id") or row["_id"], "contact": lead.highlevel_contact})
        elif body:
            row = api.call("PATCH", f"/contacts/{twin.contact}/tasks/{twin.code}", body)["task"]
        else:
            return ""
        theirs = {**{name: agreed[name][0] for name in ours if name in agreed}, **self._task_there(row)}
        twin.agreed = {**agree(agreed, send, theirs, ours, sent=True), "at": theirs["at"]}
        return _("Follow-up done: %s", ours["title"]) if ours["done"] else _("Follow-up: %s", ours["title"])

    def _as_task(self, ours, names, at=None):
        """What HighLevel gets. If this person has no login there, the text says whose it is."""
        user = self.env["res.users"].browse(ours["who"])
        person, text = self._person_of(user), ours["text"]
        if user and not person:
            text = "\n".join(part for part in (text, _("For %s in Odoo", user.name)) if part)
        values = {"title": ours["title"], "text": text, "day": self._due(ours["day"], at), "done": ours["done"], "who": person}
        wanted = {*names, *(["text"] if "who" in names else [])}
        return {NAMES[name]: value for name, value in values.items() if name in wanted and (name != "who" or value)}

    def _task_again(self, lead, ours, api):
        """The last try broke off. If the task did arrive, it is there without a follow-up here."""
        known = self.env["highlevel.twin"].search([("kind", "=", "task"), ("contact", "=", lead.highlevel_contact)]).mapped("code")
        rows = api.call("GET", f"/contacts/{lead.highlevel_contact}/tasks")["tasks"]
        rows = [row for row in rows if (row.get("id") or row.get("_id")) not in known and row.get("title") == ours["title"]]
        return next((row for row in rows if self._task_there(row)["day"] == ours["day"]), None)

    def _task_gone_out(self, trip, api, again):
        contact, _slash, code = trip.code.partition("/")
        try:
            api.call("DELETE", f"/contacts/{contact}/tasks/{code}", deleteTask="true")
        except HighLevelError as error:
            if error.kind != "gone":
                raise
        return _("Follow-up taken off")

    # ------------------------------------------------------------ there -> here
    def _tasks_in(self, api):
        """Open tasks come with one list for the whole account. Those that are missing in it are done, or were deleted."""
        leads = self.env["crm.lead"].search([("highlevel_contact", "!=", False), ("highlevel_id", "!=", False), ("highlevel_gone", "=", False)])
        contacts, there = set(leads.mapped("highlevel_contact")), {}
        twins = {twin.code: twin for twin in self.env["highlevel.twin"].search([("kind", "=", "task")])}
        for row in api.open_tasks():
            if row.get("contactId") in contacts or row["id"] in twins:
                there[row["id"]] = row
        self = self._start_the_clock()
        todos = {todo.id: todo for todo in self.env["mail.activity"].browse([twin.number for twin in twins.values()]).exists()}
        for code, row in there.items():
            self._task_in(row, twins.get(code), todos)
            self._breathe()
        for code, twin in twins.items():
            todo = todos.get(twin.number)
            if todo and todo.active and code not in there:
                self._task_missing(twin, todo, api)
                self._breathe()
        self._tasks_new_here(leads)

    def _task_in(self, row, twin, todos):
        theirs = self._task_there(row)
        if not twin:
            lead = self.env["crm.lead"]._highlevel_for(row["contactId"])
            user = self._user_of(theirs["who"])
            old = not self.last_look or lead.highlevel_since > self.last_look  # it comes along with its lead
            todo = self.env["mail.activity"].with_context(**(self._brings() if old else {})).create({
                "res_model_id": self.env["ir.model"]._get_id("crm.lead"), "res_id": lead.id,
                "activity_type_id": self.env.ref("mail.mail_activity_data_todo").id, "summary": theirs["title"], "note": self._note_of(theirs, user),
                "date_deadline": theirs["day"], "user_id": user.id})
            agreed = {**agree({}, todo._highlevel_ours(), theirs, todo._highlevel_ours()), "at": theirs["at"]}
            self.env["highlevel.twin"].create({
                "kind": "task", "number": todo.id, "code": row["id"], "contact": row["contactId"], "agreed": agreed})
            if self.last_look:  # the first time, they come along with their leads
                self.env["highlevel.trip"]._note("task", lead, _("Follow-up: %s", theirs["title"]))
        elif todo := todos.get(twin.number):
            if twin.contact != row["contactId"]:  # two contacts became one there
                twin.contact = row["contactId"]
            self._task_changed(twin, todo, theirs)

    def _task_changed(self, twin, todo, theirs):
        take, send = changes(twin.agreed or {}, theirs, todo._highlevel_ours())
        if take:
            fields_here = {"title": "summary", "day": "date_deadline"}
            values = {fields_here[name]: theirs[name] for name in take if name in fields_here}
            user = self._user_of(theirs["who"])
            if "who" in take:
                values["user_id"] = user.id
            if {"who", "text"} & set(take):
                values["note"] = self._note_of(theirs, user)
            if "done" in take:
                values["active"] = not theirs["done"]
            todo.write(values)
            lead, words = self.env["crm.lead"].browse(todo.res_id), _("Follow-up: %s", theirs["title"])
            if theirs["done"] and "done" in take:
                lead._message_log(body=_("Done in GoHighLevel: %s", theirs["title"]))
                words = _("Follow-up done: %s", theirs["title"])
            self.env["highlevel.trip"]._note("task", lead, words)
            names = [*take, "text"] if "who" in take else take  # whose it is stands in the text here
            twin.agreed = {**agree(twin.agreed, names, theirs, todo._highlevel_ours()), "at": theirs["at"]}
        if send:
            self.env["highlevel.trip"]._add("task", todo, lead=self.env["crm.lead"].browse(todo.res_id))

    def _note_of(self, theirs, user):
        """If nobody here has that login, the follow-up says whose it is."""
        name = "" if user else self._name_of(theirs["who"])
        lines = [line for line in (theirs["text"], _("For %s in GoHighLevel", name) if name else "") if line]
        return plaintext2html("\n".join(lines)) if lines else False

    def _task_missing(self, twin, todo, api):
        """Not in the list of open tasks: done there, or deleted. Or the list is late."""
        lead = self.env["crm.lead"].browse(todo.res_id)
        for contact in filter(None, dict.fromkeys([twin.contact, lead.highlevel_contact])):  # if two became one there, the tasks moved along
            try:
                theirs = self._task_there(api.call("GET", f"/contacts/{contact}/tasks/{twin.code}")["task"])
            except HighLevelError as error:
                if error.kind != "gone":
                    raise
            else:
                twin.contact = contact
                return self._task_changed(twin, todo, theirs)
        self.env["highlevel.trip"]._note("task", lead, _("Follow-up taken off: %s", todo.summary or ""))
        twin.unlink()
        return todo.unlink()

    def _tasks_new_here(self, leads):
        """Open follow-ups here that nobody has told GoHighLevel about, for example because a lead was joined with one that is there."""
        known = set(self.env["highlevel.twin"].search([("kind", "=", "task")]).mapped("number"))
        todos = self.env["mail.activity"].search([("res_model", "=", "crm.lead"), ("res_id", "in", leads.ids), ("active", "=", True)])
        for todo in todos.filtered(lambda todo: todo.id not in known):
            self.env["highlevel.trip"]._add("task", todo, lead=self.env["crm.lead"].browse(todo.res_id))
