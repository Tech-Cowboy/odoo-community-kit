"""A stand-in for Enterprise: just enough of its API, without a network. Every model is a dict of rows."""
import base64
from hashlib import sha1
from unittest.mock import patch

from odoo import fields
from odoo.tests import TransactionCase, new_test_user

ME = 7  # the bridge user over there
LINKS = {"job_id": "hr.job", "stage_id": "hr.recruitment.stage", "recruiter_id": "hr.employee.public", "refuse_reason_id": "hr.applicant.refuse.reason",
         "partner_id": "res.partner", "create_uid": "res.users"}
EMPTY = {
    "hr.applicant": {
        "email_from": False, "partner_phone": False, "linkedin_profile": False, "availability": False, "priority": "0", "kanban_state": "normal",
        "applicant_notes": False, "active": True, "job_id": False, "stage_id": False, "recruiter_id": False, "refuse_reason_id": False, "categ_ids": [],
        "partner_id": False, "refuse_date": False, "talent_pool_ids": False, "create_date": "2026-11-03 09:15:00"},
    "res.partner": {"email": False, "phone": False, "function": False, "active": True, "x_studio_staff": False},
    "hr.recruitment.stage": {"sequence": 1, "fold": False, "hired_stage": False},
    "mail.message": {
        "model": "hr.applicant", "message_type": "comment", "subject": False, "body": "", "email_from": False, "partner_ids": [], "attachment_ids": [],
        "date": "2026-11-03 10:00:00", "subtype_id.internal": False},
    "ir.attachment": {"res_model": "hr.applicant", "res_field": False, "type": "binary"},
}


class Enterprise:

    def __init__(self):
        self.tables, self.last, self.emails, self.down = {}, 100, [], False
        self.add("res.users", id=1, name="Website")
        self.add("res.users", id=ME, name="Staff Bridge")
        for number, (name, hired) in enumerate((("New", False), ("First Interview", False), ("Contract Signed", True)), 1):
            self.add("hr.recruitment.stage", id=number, name=name, hired_stage=hired, sequence=number)
        self.add("hr.job", id=1, name="Greenhouse Helper")
        self.add("hr.applicant.refuse.reason", id=1, name="Does not fit")

    # ------------------------------------------------------------ what people do over there
    def add(self, model, **values):
        self.last += 1
        row = {"id": self.last, "create_uid": 1, **EMPTY.get(model, {}), **values}
        if model == "ir.attachment":
            row["file_size"], row["checksum"] = len(row["raw"]), sha1(row["raw"]).hexdigest()
        if model == "mail.message":
            row.setdefault("message_id", f"<{self.last}@there.example>")
        self.tables.setdefault(model, {})[row["id"]] = row
        return row["id"]

    def apply(self, name="Casey Moreno", resume=b"%PDF-1.4 my resume", file="resume.pdf", **values):
        email = f"{name.split()[0].lower()}@mail.example"
        contact = self.add("res.partner", name=name, email=email)
        applicant = self.add("hr.applicant", **{
            "partner_name": name, "email_from": email, "partner_id": contact, "job_id": 1, "stage_id": 1, **values})
        if resume:
            self.add("ir.attachment", name=file, raw=resume, res_id=applicant)
        return applicant

    def row(self, number, model="hr.applicant"):
        return self.tables[model][number]

    def all(self, model):
        return list(self.tables.get(model, {}).values())

    # ------------------------------------------------------------ the API
    def fits(self, row, leaf):
        name, how, value = leaf
        have = row.get(name, False)
        if name == "email_normalized":
            have = row["email"]
        return {"=": lambda: have == value or isinstance(have, list) and value in have, "!=": lambda: bool(have) if value is False else have != value,
                "in": lambda: have in value, "not in": lambda: have not in value, "<=": lambda: have <= value, ">=": lambda: have >= value,
                "=ilike": lambda: have.lower() == value.replace("\\", "").lower()}[how]()

    def matches(self, row, domain):
        """A domain is read from the end: “|” and “&” join the two before them."""
        stack = []
        for part in reversed(domain):
            if part in ("|", "&"):
                one, two = stack.pop(), stack.pop()
                stack.append(one or two if part == "|" else one and two)
            else:
                stack.append(self.fits(row, part))
        return all(stack)

    def shown(self, row):
        """As the API answers: a link is its number and its name."""
        return {name: [value, self.tables[LINKS[name]][value]["name"]] if value and name in LINKS else value for name, value in row.items()}

    def __call__(self, _self, model, method, ids=(), domain=(), vals_list=(), vals=None, limit=None, **values):
        if self.down:
            raise ValueError("Enterprise did not answer")
        if (model, method) == ("res.users", "context_get"):
            return {"uid": ME}
        table = self.tables.setdefault(model, {})
        hidden = values.get("context", {}).get("active_test", True) and any("active" in row for row in table.values())
        found = [row for row in table.values() if self.matches(row, list(domain)) and (not hidden or row["active"])][:limit]
        if method == "create":
            return [self.add(model, **{**self.plain(one), "create_uid": ME}) for one in vals_list]
        if method == "write":
            return [table[number].update(self.plain(vals)) for number in ids]
        if method == "unlink":
            return [table.pop(number) for number in ids]
        if method == "read":
            return [self.shown({**table[number], "raw": self.content(table[number])}) for number in ids]
        if method == "search_read":
            return [self.shown(row) for row in found]
        if method in ("search", "search_count"):
            return [row["id"] for row in found] if method == "search" else len(found)
        return getattr(self, method)(ids, **values)

    def plain(self, values):
        values = {name: value[0][2] if isinstance(value, list) and value and value[0] and value[0][0] == 6 else value for name, value in values.items()}
        if "raw" in values:
            values["raw"] = base64.b64decode(values["raw"])
        return values

    def content(self, row):
        return {"content": base64.b64encode(row["raw"]).decode(), "size": len(row["raw"])} if "raw" in row else False

    def action_unarchive(self, ids, **_values):
        for number in ids:
            self.row(number).update(active=True, refuse_reason_id=False, stage_id=1)

    def action_archive(self, ids, **_values):
        for number in ids:
            self.row(number)["active"] = False

    def action_refuse_reason_apply(self, ids):
        for dialog in (self.row(number, "applicant.get.refuse.reason") for number in ids):
            for number in dialog["applicant_ids"]:
                self.row(number).update(active=False, refuse_reason_id=dialog["refuse_reason_id"], refuse_date=str(fields.Datetime.now()))
                if dialog.get("send_mail", True):
                    self.emails.append((self.row(number)["email_from"], "refused"))

    def message_post(self, ids, context=None, subtype_xmlid=None, body_is_html=False, **values):
        number = self.add("mail.message", res_id=ids[0], **{"subtype_id.internal": subtype_xmlid == "mail.mt_note"}, **values)
        self.emails += [(self.row(contact, "res.partner")["email"], values["subject"]) for contact in values["partner_ids"]]
        return [number]


class BridgeCase(TransactionCase):
    """A Community with the stand-in on the other side, and somebody who looks after the applicants."""

    def setUp(self):
        super().setUp()
        self.there = ask = Enterprise()
        self.startPatcher(patch.object(self.registry["staff.bridge.enterprise"], "_ask", lambda *args, **values: ask(*args, **values)))
        self.startPatcher(patch.object(self.registry["staff.bridge.enterprise"], "contacts", lambda _self, domain: [
            {"contact": row["id"], "on_staff": row["x_studio_staff"],
             "values": {"name": row["name"], "work_email": row["email"], "work_phone": row["phone"], "job_title": row["function"]}}
            for row in ask.all("res.partner") if ask.matches(row, domain)]))
        for name, value in {"key": "test", "field": "x_studio_staff", "applicant_jobs": ""}.items():
            self.env["ir.config_parameter"].set_str(f"staff_bridge.{name}", value)
        self.jobs = self.env["staff.bridge.job"]
        self.jobs.search([]).unlink()
        self.dana = new_test_user(self.env, "dana.test", name="Dana Whitlock", email="dana@juniperlane.example",
                                  groups="base.group_user,base.group_partner_manager,hr_recruitment.group_hr_recruitment_user")
        self.applicants = self.env["hr.applicant"].with_user(self.dana).with_context(active_test=False)
        # Emails that would leave from here. In every test of this package there are none for people outside.
        self.mails = self.env["mail.mail"].sudo()
        self.before = self.mails.search([]).ids

    def sent_from_here(self):
        self.env.flush_all()
        self.env.cr.precommit.run()  # Odoo writes the emails of a stage at the very end
        return self.mails.search([("id", "not in", self.before)])

    def compare(self):
        """Our part of the hourly comparison. Each package has its own stand-in for Enterprise, which knows nothing of the others."""
        return self.jobs._comparisons()["Applicants"]()

    def run_queue(self):
        while waiting := self.jobs.search([("state", "=", "waiting")], order="id"):
            for job in waiting:
                job._run()
                self.assertEqual(job.state, "done", job.result)
        self.env.invalidate_all()

    def hear(self, number, kind="applicant"):
        """The webhook called."""
        self.jobs._add_work("in", kind, number)
        self.run_queue()

    def arrive(self, **values):
        number = self.there.apply(**values)
        self.hear(number)
        return number, self.applicants.search([("bridge_number", "=", number)])
