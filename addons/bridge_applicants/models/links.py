"""The same thing on both sides. Jobs, stages, tags, reasons and recruiters have other numbers there, so they go by their name."""
from odoo import api, fields, models
from odoo.tools.sql import escape_like_value

PLAIN = ["partner_name", "email_from", "partner_phone", "linkedin_profile", "availability", "priority", "kanban_state", "applicant_notes", "active"]
LINKS = ["job_id", "stage_id", "recruiter_id", "refuse_reason_id"]
SHARED = [*PLAIN, *LINKS, "categ_ids"]  # what travels. Files and messages have their own way.
STAGE = ["name", "sequence", "fold", "hired_stage"]


class Applicant(models.Model):
    _inherit = "hr.applicant"

    def _bridge_ours(self):
        """What we have, in the form in which it is kept in bridge_agreed."""
        self.ensure_one()
        return {**{name: self[name] or False for name in PLAIN}, "availability": fields.Date.to_string(self.availability),
                **{name: self[name].id for name in LINKS}, "categ_ids": sorted(self.categ_ids.ids)}

    @api.model
    def _bridge_rows(self, domain):
        """Applicants of Enterprise, in our own words. Links are names."""
        there = self.env["staff.bridge.enterprise"]
        rows = there._ask("hr.applicant", "search_read", domain=[("talent_pool_ids", "=", False), *domain], context={"active_test": False},
                          fields=[*SHARED, "partner_id", "refuse_date", "create_uid", "create_date"])
        numbers = sorted({number for row in rows for number in row["categ_ids"]})
        tags = {tag["id"]: tag["name"] for tag in there._ask("hr.applicant.category", "read", ids=numbers, fields=["name"])} if numbers else {}
        return [{
            "number": row["id"],
            "for_us": there._job_travels(row["job_id"] and row["job_id"][1]),
            "made_by": row["create_uid"][0],
            "contact": row["partner_id"] and row["partner_id"][0],
            "applied": row["create_date"],
            "refused": row["refuse_date"],
            "values": {**{name: row[name] or False for name in PLAIN}, **{name: row[name] and row[name][1] for name in LINKS},
                       "categ_ids": sorted(tags[number] for number in row["categ_ids"])},
        } for row in rows]

    # ------------------------------------------------------------ their name -> our record
    @api.model
    def _bridge_here(self, field, name):
        """Our record of that name. Made when missing, except for people: only the Staff Bridge makes employees."""
        Model = self.env[self._fields[field].comodel_name].sudo()
        if not name:
            return Model
        same = [("name", "=ilike", escape_like_value(name))]
        if "company_id" in Model._fields:  # a job or a recruiter of another company can have the same name
            same.append(("company_id", "in", [False, self.env["res.users"]._bridge_company().id]))
        # Rather one that was archived than a second one of the same name.
        found = Model.with_context(active_test=True).search(same, limit=1) or Model.with_context(active_test=False).search(same, limit=1)
        if found or field == "recruiter_id":
            return found
        if field == "stage_id":
            [row] = self.env["staff.bridge.enterprise"]._ask("hr.recruitment.stage", "search_read", domain=[("name", "=", name)], fields=STAGE, limit=1)
            # The hired stage is the same one, whatever each side calls it.
            return row["hired_stage"] and Model.search([("hired_stage", "=", True)], limit=1) or Model.create({name: row[name] for name in STAGE})
        return Model.create({"name": name})

    # ------------------------------------------------------------ our record -> theirs
    @api.model
    def _bridge_there(self, record):
        """(number, name) of the one over there. Made when missing. For a recruiter who has no employee record there: (None, None)."""
        ask = self.env["staff.bridge.enterprise"]._ask
        people = record._name == "hr.employee"
        model = "hr.employee.public" if people else record._name  # the public one may be read by every user
        tries = [([("name", "=ilike", escape_like_value(record.name))], active) for active in (True, False)]
        if record._name == "hr.recruitment.stage" and record.hired_stage:
            tries.append(([("hired_stage", "=", True)], True))
        for domain, active in tries:
            if rows := ask(model, "search_read", domain=domain, fields=["name"], limit=1, context={"active_test": active}):
                return rows[0]["id"], rows[0]["name"]
        if people:
            return None, None
        values = {name: record[name] for name in (STAGE if record._name == "hr.recruitment.stage" else ["name"])}
        return ask(model, "create", vals_list=[values])[0], record.name
