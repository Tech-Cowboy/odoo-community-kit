"""A stand-in for Enterprise: just enough of its API, without a network. It answers the way Odoo's own API does: many2one fields as [number, name], a
read of something deleted with an empty list, and a read of something hidden with an error."""
from unittest.mock import patch

from odoo import fields
from odoo.tests import TransactionCase, new_test_user

from odoo.addons.staff_bridge.models.enterprise import EnterpriseError

ME, ALEX, DANA = 7, 20, 21  # the bridge user over there, and two people
ONE = {"project_id": "project.project", "parent_id": "project.task", "stage_id": "project.task.type",
       "user_id": "res.users", "create_uid": "res.users", "author_id": "res.partner", "partner_id": "res.partner"}
MANY = {"tag_ids", "user_ids", "project_ids", "allowed_internal_user_ids", "attachment_ids"}
TESTS = {
    "=": lambda a, b: a == b or (not a and not b), "!=": lambda a, b: a != b, ">=": lambda a, b: bool(a) and a >= b,
    "=ilike": lambda a, b: str(a).lower() == b.lower(),
    "in": lambda a, b: bool(set(a) & set(b)) if isinstance(a, list) else a in b, "not in": lambda a, b: a not in b,
}
EMPTY = {
    "project.project": {
        "description": False, "date_start": False, "date": False, "active": True, "tag_ids": [], "user_id": ALEX, "allowed_internal_user_ids": [],
        "privacy_visibility": "employees", "is_template": False},
    "project.task": {
        "description": False, "project_id": False, "parent_id": False, "stage_id": False, "state": "01_in_progress", "priority": "0", "date_deadline": False,
        "active": True, "tag_ids": [], "user_ids": [], "recurring_task": False, "is_template": False, "write_date": "2999-01-01 00:00:00"},
    "project.task.type": {"sequence": 1, "fold": False, "user_id": False, "project_ids": []},
    "project.tags": {"color": 3},
    "mail.message": {
        "model": "project.task", "message_type": "comment", "subtype_id.internal": True, "email_from": False, "attachment_ids": [],
        "date": "2999-01-01 00:00:00"},
    "ir.attachment": {},
}


class Enterprise:
    def __init__(self):
        self.last, self.calls, self.hidden, self.planning, self.breaks = 100, [], set(), False, None
        self.rows = {model: {} for model in EMPTY}
        self.rows["res.users"] = {
            ME: {"name": "Staff Bridge", "login": "bridge@juniperlane.example", "email": "bridge@juniperlane.example", "share": False, "partner_id": 1007},
            ALEX: {"name": "Alex Juniper", "login": "alex", "email": "Alex@juniperlane.example", "share": False, "partner_id": 1020},
            DANA: {"name": "Dana Whitlock", "login": "dana@juniperlane.example", "email": False, "share": False, "partner_id": 1021},
        }
        self.rows["res.partner"] = {user["partner_id"]: {"name": user["name"]} for user in self.rows["res.users"].values()}

    def make(self, model, by=ALEX, **values):
        self.last += 1
        given = {name: list(value) if isinstance(value, list) else value for name, value in values.items() if name not in MANY}
        self.rows[model][self.last] = {"create_uid": by, **EMPTY[model], **given}
        self.put(model, self.last, **{name: value for name, value in values.items() if name in MANY})
        return self.last

    def put(self, model, number, **values):
        row = self.rows[model][number]
        for name, value in values.items():
            if name in MANY and value and isinstance(value[0], (list, tuple)):
                for how, each in value:
                    row[name] = [*row[name], each] if how == 4 else [other for other in row[name] if other != each]
            else:
                row[name] = value

    def matches(self, row, domain):
        def term(rest):
            first = rest.pop(0)
            if first in ("|", "&"):
                left, right = term(rest), term(rest)
                return left or right if first == "|" else left and right
            name, how, value = first
            return TESTS[how](row.get(name), value)
        rest, found = list(domain), True
        while rest:
            found = term(rest) and found
        return found

    def show(self, row, names):
        shown = {"id": row["id"]}
        for name in names:
            value = row[name]
            shown[name] = [value, self.rows[ONE[name]].get(value, {}).get("name", "")] if name in ONE and value else value
        return shown

    def __call__(self, _self, model, method, ids=(), context=None, **values):
        self.calls.append((model, method, {**values, "context": context or {}}))
        if (model, method) == self.breaks:  # it is done over there, but the answer gets lost
            self.breaks = None
            self(_self, model, method, ids, context, **values)
            raise EnterpriseError("Enterprise did not answer")
        rows = self.rows.get(model, {})
        if method == "context_get":
            return {"uid": ME}
        if method == "fields_get":
            return {"planned_date_begin": {"type": "datetime"}} if self.planning else {}
        if method == "create":
            return [self.make(model, by=ME, **each) for each in values["vals_list"]]
        if method == "message_post":
            message = {name: values[name] for name in ("body", "author_id", "message_id", "message_type", "date")}
            return [self.make("mail.message", by=ME, res_id=ids[0], email_from=values.get("email_from", False), **message)]
        if set(ids) & self.hidden:
            raise EnterpriseError(f"Enterprise said 403: the bridge user may not do this with {model}")
        if method == "write":
            return [self.put(model, number, **values["vals"]) for number in ids] and True
        if method == "read":
            return [self.show({"id": number, **rows[number]}, values["fields"]) for number in ids if number in rows]
        # Not said and then missing would be a surprise in real life: an archived record is only found if somebody asks for it.
        old = (context or {}).get("active_test") is False
        found = [{"id": number, **row} for number, row in rows.items() if number not in self.hidden and (old or row.get("active", True))]
        found = [row for row in found if self.matches(row, values["domain"])]
        return [row["id"] for row in found] if method == "search" else [self.show(row, values["fields"]) for row in found]

    def written(self):
        """What was changed over there since the last time somebody asked."""
        calls, self.calls = [(model, method) for model, method, _values in self.calls if method in ("create", "write", "message_post")], []
        return calls


class Case(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dana = new_test_user(cls.env, "dana@juniperlane.example", "project.group_project_manager", name="Dana Whitlock", email="dana@juniperlane.example")
        cls.owen = new_test_user(cls.env, "owen@juniperlane.example", "base.group_user", name="Owen Pryce", email="owen@juniperlane.example")
        cls.lena = new_test_user(cls.env, "lena@juniperlane.example", "base.group_user", name="Lena Marsh", email="lena@juniperlane.example")

    def setUp(self):
        super().setUp()
        self.there = there = Enterprise()
        self.startPatcher(patch.object(self.registry["staff.bridge.enterprise"], "_ask", lambda *args, **values: there(*args, **values)))
        # The people of the Staff Bridge have their own tests.
        self.startPatcher(patch.object(self.registry["staff.bridge.enterprise"], "contacts", lambda *args: []))
        self.env["ir.config_parameter"].set_str("bridge_projects.start", False)
        self.jobs, self.projects, self.tasks = self.env["staff.bridge.job"], self.env["project.project"], self.env["project.task"]
        self.jobs.search([]).unlink()
        self.crew = there.make("project.tags", name="Crew")
        self.number = there.make("project.project", name="Spring opening", tag_ids=[self.crew])
        self.stages = {
            name: there.make("project.task.type", name=name, sequence=at, fold=name == "Done", project_ids=[self.number])
            for at, name in enumerate(["To do", "Doing", "Done"])}

    def compare(self):
        """Our part of the hourly comparison. Each package has its own stand-in for Enterprise, which knows nothing of the others."""
        return self.jobs._comparisons()["Projects"]()

    def run_queue(self, fine=True):
        """Everything that waits, in its order. Says what each job answered."""
        said = []
        while waiting := self.jobs.search([("state", "=", "waiting"), ("tries", "=", 0)], order="id"):
            for job in waiting:
                job._run()
                said.append(job.result)
                if fine:
                    self.assertEqual(job.state, "done", job.result)
        return said

    def run_again(self, job):
        """Its next try has come."""
        job.next_try = fields.Datetime.now()
        job._run()

    def arrive(self, kind, number):
        self.jobs._add_work("in", kind, number)
        return self.run_queue()

    def link(self):
        self.arrive("project", self.number)
        return self.projects.search([("bridge_number", "=", self.number)])

    def make_there(self, name, **values):
        return self.there.make("project.task", name=name, **{"project_id": self.number, "stage_id": self.stages["To do"], **values})

    def ours(self, number):
        return self.tasks.with_context(active_test=False).search([("bridge_number", "=", number)])

    def theirs(self, task):
        return self.there.rows["project.task"][task.bridge_number]
