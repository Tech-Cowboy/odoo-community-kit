"""A stand-in for Enterprise: a few tables, and just enough of its API to read and write them. No network."""
import itertools
from unittest.mock import patch

from odoo import fields
from odoo.tests import TransactionCase, new_test_user

from odoo.addons.staff_bridge.models.enterprise import EnterpriseError

ME, DANA = 7, 8  # the bridge user over there, and somebody with a login on both sides
HOW = {
    "=": lambda a, b: a == b, "!=": lambda a, b: a != b, "in": lambda a, b: a in b, ">=": lambda a, b: str(a) >= b,
    "=ilike": lambda a, b: (a or "").lower() == b.replace("\\", "").lower(),
}


class Enterprise:

    def __init__(self):
        self.count, self.calls, self.sent, self.refuse, self.down = itertools.count(100), [], [], set(), False
        self.tables = {
            "res.users": {ME: {"name": "Staff Bridge", "email": "bridge@juniperlane.example", "partner_id": 70, "company_id": 1}},
            "res.partner": {70: {"name": "Staff Bridge", "email": "bridge@juniperlane.example", "inside": True}, 80: {"name": "Dana Whitlock", "inside": True}},
            "res.company": {1: {"name": "Juniper Lane Nursery", "email": "hello@juniperlane.example"}},
            "crm.stage": {
                number: {"name": name, "sequence": number, "is_won": name == "Won", "fold": name == "Won"}
                for number, name in enumerate(["New", "Qualified", "Site visit", "Won"], 1)},
            "crm.team": {1: {"name": "Website"}, 2: {"name": "Wholesale"}},
            "crm.lost.reason": {1: {"name": "Too expensive"}},
            "mail.activity.type": {1: {"name": "Call", "res_model": False}, 2: {"name": "To-Do", "res_model": False}},
            "crm.tag": {}, "crm.lead": {}, "mail.message": {}, "mail.activity": {}, "ir.attachment": {},
        }
        self.tables["res.users"][DANA] = {"name": "Dana Whitlock", "email": "dana@juniperlane.example", "partner_id": 80, "company_id": 1}

    # -------------------------------------------------- what the tests do over there
    def add(self, model, by=2, **values):
        looks = {}
        if model == "crm.lead":
            empty = ("contact_name", "partner_name", "email_from", "phone", "description", "user_id", "lost_reason_id", "date_deadline")
            looks = {name: False for name in (*empty, "partner_id", "company_id", "lost")}
            looks |= {"stage_id": 1, "team_id": 1, "tag_ids": [], "priority": "0", "expected_revenue": 0.0, "type": "opportunity", "active": True}
        if model == "mail.message":
            looks = {"model": "crm.lead", "message_type": "email", "author_id": False, "email_from": False, "subject": False}
            looks |= {"attachment_ids": [], "subtype_id": 1, "date": "2026-01-05 10:00:00"}
        if model == "mail.activity":
            looks = {"res_model": "crm.lead", "summary": False, "user_id": False, "activity_type_id": 1, "active": True, "feedback": False}
        number = next(self.count)
        self.tables[model][number] = {**looks, "create_uid": by, "create_date": "2999-01-01", **values}
        self.tables[model][number].setdefault("message_id", f"<{number}@enterprise.example>")
        return number

    def lead(self, number):
        return self.tables["crm.lead"][number]

    def said(self, lead):
        return [row for row in self.tables["mail.message"].values() if row["res_id"] == lead]

    def names(self, model, numbers):
        return sorted(self.tables[model][number]["name"] for number in numbers)

    # -------------------------------------------------- its API
    def value(self, model, number, name):
        row = self.tables[model][number]
        if name == "id":
            return number
        if name == "won_status":
            return "lost" if row["lost"] else "won" if self.tables["crm.stage"][row["stage_id"]]["is_won"] else "pending"
        if name == "email_normalized":
            return (row.get("email") or "").lower()
        if name == "subtype_id.internal":
            return row["subtype_id"] == 2
        if name == "author_id.partner_share":
            return bool(row["author_id"]) and not self.tables["res.partner"][row["author_id"]].get("inside")
        if name in ("login", "share"):
            return row.get(name, "" if name == "login" else False)
        return row[name]

    def found(self, model, domain):
        def matches(number):
            stack = []
            for part in reversed(domain):
                if isinstance(part, str):
                    one, two = stack.pop(), stack.pop()
                    stack.append(one and two if part == "&" else one or two)
                else:
                    stack.append(HOW[part[1]](self.value(model, number, part[0]), part[2]))
            return all(stack)
        return [number for number in self.tables[model] if matches(number)]

    def rows(self, model, numbers, names):
        links = {
            "stage_id": "crm.stage", "team_id": "crm.team", "lost_reason_id": "crm.lost.reason", "user_id": "res.users", "partner_id": "res.partner",
            "company_id": "res.company", "author_id": "res.partner", "activity_type_id": "mail.activity.type"}
        rows = []
        for number in numbers:
            row = {"id": number}
            for name in names:
                value = self.value(model, number, name) if (name in ("login", "won_status")) else self.tables[model][number].get(name, False)
                if name in links and value:
                    value = [value, self.tables[links[name]][value]["name"]]
                row[name] = [value, ""] if name == "create_uid" else value
            rows.append(row)
        return rows

    def write(self, model, number, values):
        values = {name: value[0][2] if name.endswith("_ids") and value and isinstance(value[0], (tuple, list)) else value for name, value in values.items()}
        if values.get("phone"):
            values["phone"] = "+1 " + values["phone"].removeprefix("+1 ")  # Odoo likes to write numbers its own way
        self.tables[model][number].update(values)

    def __call__(self, _self, model, method, **values):
        self.calls.append((model, method))
        if self.down:
            raise EnterpriseError("Enterprise did not answer.")
        if method == "context_get":
            return {"uid": ME}
        if method == "create":
            if model in self.refuse:
                raise EnterpriseError(f"Enterprise said 403: the bridge user may not do this with {model}")
            unknown = {name for looks in values["vals_list"] for name in looks} - {"name", "email", "phone"} if model == "res.partner" else None
            if unknown:
                raise EnterpriseError(f"Enterprise said 500: Invalid field {unknown}")
            numbers = [self.add(model, by=ME) for _values in values["vals_list"]]
            for number, looks in zip(numbers, values["vals_list"]):
                self.write(model, number, looks)
            return numbers
        ids = values.get("ids", [])
        if method == "read":
            return self.rows(model, [number for number in ids if number in self.tables[model]], values["fields"])
        if method == "search_count":
            return len(self.found(model, values["domain"]))
        if method in ("search", "search_read"):
            numbers = self.found(model, values["domain"])[:values.get("limit")]
            return numbers if method == "search" else self.rows(model, numbers, values["fields"])
        if method == "write":
            return [self.write(model, number, values["vals"]) for number in ids]
        if method == "message_post":
            inside = values["subtype_xmlid"] == "mail.mt_note"
            number = self.add(
                "mail.message", by=ME, res_id=ids[0], message_type="comment", message_id=values["message_id"], body=values["body"],
                author_id=values.get("author_id", 70), subtype_id=2 if inside else 1, attachment_ids=values["attachment_ids"])
            for partner in values.get("partner_ids", []):
                self.sent.append((values["email_from"], self.tables["res.partner"][partner]["email"], values["body"]))
            return number
        if method == "activity_schedule":
            values = {name: value for name, value in values.items() if name not in ("ids", "context")}
            return [self.add("mail.activity", by=ME, res_id=ids[0], **values)]
        if method == "action_feedback":
            return self.tables[model][ids[0]].update(active=False, feedback=values["feedback"])
        if method == "unlink":
            return self.tables[model].pop(ids[0])
        if method == "action_unarchive":
            return self.tables[model][ids[0]].update(active=True)
        if method == "action_set_lost":
            return self.lead(ids[0]).update(active=False, lost=True, lost_reason_id=values["lost_reason_id"])
        if method == "action_restore":
            return self.lead(ids[0]).update(active=True, lost=False, lost_reason_id=False)
        if method == "action_archive":
            return self.lead(ids[0]).update(active=False)
        raise NotImplementedError((model, method))


class BridgeCase(TransactionCase):

    def setUp(self):
        super().setUp()
        self.there = there = Enterprise()
        self.startPatcher(patch.object(self.registry["staff.bridge.enterprise"], "_ask", lambda *args, **values: there(*args, **values)))
        self.leads, self.jobs = self.env["crm.lead"].with_context(active_test=False), self.env["staff.bridge.job"]
        self.jobs.search([]).unlink()
        self.leads.search([]).with_context(from_bridge=True).unlink()
        self.setting("staff_bridge.key", "test")
        self.setting("staff_bridge.url", "https://enterprise.example")
        self.setting("bridge_leads.which", "all")
        owen, dana = "owen@juniperlane.example", "dana@juniperlane.example"
        self.owen = new_test_user(self.env, owen, "base.group_user,sales_team.group_sale_salesman", name="Owen Pryce", email=owen)
        self.dana = new_test_user(self.env, dana, "base.group_user,sales_team.group_sale_manager", name="Dana Whitlock", email=dana)

    def setting(self, name, value):
        self.env["ir.config_parameter"].set_str(name, value)

    def trouble(self, lead):
        """What Owen reads on the lead when he opens it now."""
        lead.invalidate_recordset(["bridge_trouble"])
        return lead.with_user(self.owen).bridge_trouble

    def run_queue(self, state="done"):
        """All that waits, as if enough time had passed since the last try."""
        waiting = self.jobs.search([("state", "=", "waiting")], order="id")
        waiting.next_try = fields.Datetime.now()
        for job in waiting:
            job._run()
            self.assertEqual(job.state, state, job.result)

    def arrive(self, **values):
        """A lead comes in over there, and its webhook gets here."""
        number = self.there.add("crm.lead", **{"name": "40 lavender plants", "contact_name": "Rosa Delgado", "email_from": "rosa@delgado.example", **values})
        return number, self.changed(number)

    def changed(self, number):
        self.jobs._add_work("in", "lead", number)
        self.run_queue()
        return self.leads.search([("bridge_lead", "=", number)])
