"""What to do next at a lead, both ways: a line, a date, who, and that it's done.

These are Odoo's own activities on both sides. Somebody who has no login in Enterprise is named at the start of the line there:
"Owen Pryce: Call about the delivery". It works the other way too: whoever writes such a line there plans it for Owen."""
from odoo import api, fields, models

from .names import STAFF

NOTHING = [None, None]
WATCHED = {"summary", "date_deadline", "user_id", "activity_type_id", "active", "feedback"}


class Activity(models.Model):
    _name = "mail.activity"
    _inherit = ["mail.activity", "bridge.guard"]

    bridge_todo = fields.Integer("Follow-up in Enterprise", copy=False, readonly=True)
    bridge_agreed = fields.Json(copy=False, groups="base.group_system")  # as at the lead: {what: [there, here]}

    _bridge_once = models.UniqueIndex("(bridge_todo) WHERE bridge_todo > 0")

    # ------------------------------------------------------------ something changed here
    @api.model_create_multi
    def create(self, vals_list):
        todos = super().create(vals_list)
        todos._bridge_tell()
        return todos

    def write(self, vals):
        result = super().write(vals)
        if WATCHED & vals.keys():
            self._bridge_tell()
        return result

    def unlink(self):
        gone = [] if self.env.context.get("from_bridge") else self.filtered("bridge_todo").mapped("bridge_todo")
        result = super().unlink()
        for number in gone:
            self.env["staff.bridge.job"].sudo()._add_work("out", "lead_todo_gone", number)
        return result

    def _bridge_tell(self):
        if self.env.context.get("from_bridge"):
            return
        about = self.filtered(lambda todo: todo.res_model == "crm.lead" and todo.res_id)
        travelling = self.env["crm.lead"].sudo().with_context(active_test=False).browse(about.mapped("res_id")).exists()._bridge_travels()
        for todo in about.filtered(lambda todo: todo.res_id in travelling.ids):
            self.env["staff.bridge.job"].sudo()._add_work("out", "lead_todo", todo.id)

    # ------------------------------------------------------------ the same follow-up, in the words of each side
    def _bridge_ours(self):
        todo = self.with_context(lang=None)
        return {
            "summary": todo.summary or "", "date_deadline": str(todo.date_deadline), "user_id": todo.user_id._bridge_address(),
            "activity_type_id": todo.activity_type_id.name or "", "done": not todo.active}

    @api.model
    def _bridge_read(self, domain):
        there, leads = self.env["staff.bridge.enterprise"], self.env["crm.lead"]
        names = ["res_id", "summary", "date_deadline", "user_id", "activity_type_id", "active", "feedback", "create_uid"]
        rows = there._ask("mail.activity", "search_read", domain=[("res_model", "=", "crm.lead"), *domain], fields=names, context={"active_test": False})
        people = sorted({row["user_id"][0] for row in rows if row["user_id"]})
        people = {row["id"]: row for row in there._ask("res.users", "read", ids=people, fields=["name", "email", "login"])} if people else {}
        found = []
        for row in rows:
            person, line, who = people.get(row["user_id"] and row["user_id"][0]), row["summary"] or "", ""
            if person:
                who = leads._bridge_who(person)
            elif leads._bridge_login(STAFF + line.partition(":")[0]):
                who, line = STAFF + line.partition(":")[0].strip(), line.partition(":")[2].strip()
            found.append({
                "number": row["id"], "lead": row["res_id"], "feedback": row["feedback"] or "", "made_by": row["create_uid"] and row["create_uid"][0],
                "values": {
                    "summary": line, "date_deadline": row["date_deadline"], "user_id": who,
                    "activity_type_id": row["activity_type_id"][1] if row["activity_type_id"] else "", "done": not row["active"]}})
        return found

    # ------------------------------------------------------------ Enterprise -> Community
    @api.model
    def _bridge_in(self, number):
        rows, todo = self._bridge_read([("id", "=", number)]), self.search([("bridge_todo", "=", number)])
        if not rows:
            if not todo:
                return "Not a follow-up at a lead"
            # Asking for the lead itself tells "taken off" from "the bridge user may not look": the second is an error, and nothing is lost here.
            self.env["staff.bridge.enterprise"]._ask("crm.lead", "read", ids=self.env["crm.lead"].browse(todo.res_id).mapped("bridge_lead"), fields=["name"])
            name = todo.summary or todo.activity_type_id.name
            todo.filtered("active").unlink()
            return f"{name}. Taken off there"
        row, theirs = rows[0], rows[0]["values"]
        if not todo:
            lead = self.env["crm.lead"].search([("bridge_lead", "=", row["lead"])])
            if not lead or theirs["done"]:
                return "Not at a lead that is here" if not lead else "Done already"
            half = [("bridge_todo", "=", 0), ("res_model", "=", "crm.lead"), ("res_id", "=", lead.id), ("date_deadline", "=", theirs["date_deadline"])]
            if row["made_by"] == self.env["staff.bridge.enterprise"]._me() and self.search_count(half):
                return "Made here, its number follows"
            kind = self._bridge_kind(theirs["activity_type_id"])
            person = lead._bridge_login(theirs["user_id"])
            [todo] = lead.with_context(mail_activity_quick_update=True).activity_schedule(  # this keeps Odoo from sending an email about it
                activity_type_id=kind.id, summary=theirs["summary"], date_deadline=fields.Date.to_date(theirs["date_deadline"]), user_id=person.id)
            todo.bridge_todo = number
            todo._bridge_agree(theirs, theirs)
            return f"{lead.name}: {todo.summary or kind.name}. Planned here"
        agreed, ours = todo.bridge_agreed or {}, todo._bridge_ours()
        news = {name: value for name, value in theirs.items() if value != agreed.get(name, NOTHING)[0] and ours[name] in (agreed.get(name, NOTHING)[1], value)}
        values = {name: news[name] for name in ("summary", "date_deadline") if name in news}
        if "activity_type_id" in news:  # with another kind, Odoo gives it to whoever saves, unless told otherwise
            values.update(activity_type_id=self._bridge_kind(news["activity_type_id"]).id, user_id=todo.user_id.id)
        if "user_id" in news:
            values["user_id"] = self.env["crm.lead"]._bridge_login(news["user_id"]).id
        todo.with_context(mail_activity_quick_update=True).write(values)
        if news.get("done") and todo.active:
            todo.action_feedback(feedback=row["feedback"])
        elif news.get("done") is False and not todo.active:
            todo.action_unarchive()
        todo._bridge_agree(news, theirs)
        return f"{todo.summary or todo.activity_type_id.name}. " + (", ".join(news) or "No change")

    @api.model
    def _bridge_kind(self, name):
        kinds = self.env["mail.activity.type"].with_context(lang=None)
        return kinds.search([("name", "=", name), ("res_model", "in", (False, "crm.lead"))], limit=1) or self.env.ref("mail.mail_activity_data_todo")

    def _bridge_agree(self, names, theirs):
        ours = self._bridge_ours()
        self.bridge_agreed = {**(self.bridge_agreed or {}), **{name: [theirs[name], ours[name]] for name in names}}

    # ------------------------------------------------------------ Community -> Enterprise
    @api.model
    def _bridge_out(self, number):
        there, todo = self.env["staff.bridge.enterprise"], self.browse(number).exists()
        lead = self.env["crm.lead"].browse(todo.res_id if todo.res_model == "crm.lead" else 0).exists()
        if not lead or not lead._bridge_travels():
            return "Not at a lead that travels"
        if not lead.bridge_lead:
            lead._bridge_out(lead.id)
        ours, agreed = todo._bridge_ours(), todo.bridge_agreed or {}
        news = {name: value for name, value in ours.items() if value != agreed.get(name, NOTHING)[1]}
        person = lead._bridge_login_there(ours["user_id"])
        line = ours["summary"] or ours["activity_type_id"]
        values = {"summary": line if person or not todo.user_id else f"{todo.user_id.name}: {line}", "date_deadline": ours["date_deadline"], "user_id": person}
        kind = there._ask("mail.activity.type", "search", domain=[("name", "=", ours["activity_type_id"]), ("res_model", "in", (False, "crm.lead"))], limit=1)
        if kind:
            values["activity_type_id"] = kind[0]
        if not todo.bridge_todo:
            same = [("res_model", "=", "crm.lead"), ("res_id", "=", lead.bridge_lead), ("create_uid", "=", there._me()), ("summary", "=", values["summary"])]
            found = there._ask("mail.activity", "search", domain=[*same, ("date_deadline", "=", ours["date_deadline"])], context={"active_test": False})
            known = self.search([("bridge_todo", "in", found)]).mapped("bridge_todo")
            found = [one for one in found if one not in known] or there._ask("crm.lead", "activity_schedule", ids=[lead.bridge_lead], **values)
            todo.bridge_todo = found[0]
        elif {"summary", "date_deadline", "user_id", "activity_type_id"} & news.keys():
            there._ask("mail.activity", "write", ids=[todo.bridge_todo], vals=values)
        if news.get("done"):
            there._ask("mail.activity", "action_feedback", ids=[todo.bridge_todo], feedback=todo.feedback or "")
        elif news.get("done") is False and "done" in agreed:
            there._ask("mail.activity", "action_unarchive", ids=[todo.bridge_todo])
        rows = self._bridge_read([("id", "=", todo.bridge_todo)])
        if rows:
            todo._bridge_agree(news, rows[0]["values"])
        return f"{lead.name}: {line}. " + (", ".join(news) + " sent" if news else "No change")

    @api.model
    def _bridge_take_off_there(self, number):
        there = self.env["staff.bridge.enterprise"]
        found = there._ask("mail.activity", "search", domain=[("id", "=", number)])
        if found:
            there._ask("mail.activity", "unlink", ids=found)
        return "Taken off there" if found else "Not there any more"

    # ------------------------------------------------------------ the safety net
    @api.model
    def _bridge_compare(self, leads):
        """Open follow-ups at these leads, on both sides."""
        jobs = self.env["staff.bridge.job"]
        rows = self._bridge_read([("res_id", "in", leads.mapped("bridge_lead")), ("active", "=", True)]) if leads else []
        there = {row["number"]: row["values"] for row in rows}
        todos = self.search([("res_model", "=", "crm.lead"), ("res_id", "in", leads.ids), ("active", "=", True)])
        here = {todo.bridge_todo: todo for todo in todos if todo.bridge_todo}

        def differs(todo, values, side):
            return any(value != (todo.bridge_agreed or {}).get(name, NOTHING)[side] for name, value in values.items())

        into = [number for number, values in there.items() if number not in here or differs(here[number], values, 0)]
        into += [number for number in here if number not in there]
        out = todos.filtered(lambda todo: not todo.bridge_todo or differs(todo, todo._bridge_ours(), 1))
        for number in into:
            jobs._add_work("in", "lead_todo", number, once=True)
        for todo in out:
            jobs._add_work("out", "lead_todo", todo.id, once=True)
        return len(into) + len(out)
