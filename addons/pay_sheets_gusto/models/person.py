"""Who is on the payroll in Gusto, and who that is on our team."""
import re

from odoo import _, api, fields, models
from odoo.exceptions import AccessError


def plain(text):
    return re.sub(r"\s+", " ", text or "").strip().lower()


class GustoPerson(models.Model):
    """Name, email address, and whether the hours can go there. What somebody earns, bank accounts and tax numbers are never kept here."""
    _name = "gusto.person"
    _description = "Person in Gusto"
    _order = "matched, left, name"
    _check_company_auto = True

    name = fields.Char("In Gusto", required=True, readonly=True)
    uuid = fields.Char(required=True, readonly=True)
    company_id = fields.Many2one("res.company", required=True, readonly=True, index=True, ondelete="cascade")
    email = fields.Char(readonly=True)
    hourly = fields.Boolean("Paid by the hour", readonly=True)
    jobs = fields.Integer(readonly=True)
    left = fields.Boolean("Left there", readonly=True)
    active = fields.Boolean(default=True, readonly=True)
    employee_id = fields.Many2one("hr.employee", "On our team", ondelete="set null", check_company=True, domain="[('company_id', '=', company_id)]")
    how = fields.Selection([
        ("open", "Not matched yet"), ("email", "Same email address"), ("name", "Same name"), ("hand", "Chosen by hand"), ("nobody", "Nobody here")],
        "Matched by", required=True, default="open", readonly=True)
    matched = fields.Boolean(compute="_compute_matched", store=True)
    pay = fields.Char("Pay", compute="_compute_pay")

    _once = models.UniqueIndex("(company_id, uuid)")
    # Once per company, because each has its own account there, and somebody can change from one company to the other.
    _one_each = models.UniqueIndex("(company_id, employee_id) WHERE employee_id IS NOT NULL",
                                   "This person on our team is matched to somebody else in Gusto already.")

    @api.depends("how")
    def _compute_matched(self):
        for person in self:
            person.matched = person.how != "open"

    @api.depends("hourly", "jobs", "left")
    def _compute_pay(self):
        for person in self:
            by_hour = _("By the hour, %s jobs", person.jobs) if person.jobs > 1 else _("By the hour")
            pay = by_hour if person.hourly else _("Salary") if person.jobs else _("No job there yet")
            person.pay = _("%s, left there", pay) if person.left else pay

    def write(self, vals):
        """People choose who it is, and nothing else. What they chose stays, however often we look."""
        if not self.env.su:
            if set(vals) != {"employee_id"}:
                raise AccessError(_("Only who it is on your team can be changed here. The rest comes from Gusto."))
            super().write(vals)
            return self.sudo().write({"how": "hand" if vals["employee_id"] else "nobody"})
        return super().write(vals)

    def action_nobody(self):
        self.write({"employee_id": False})

    def action_refresh(self):
        """The button above the list. Which lines are selected makes no difference."""
        self.check_access("write")
        return self.env.company._gusto_to_connect() or self._refresh(self.env.company)

    @api.model
    def _refresh(self, company, on_payroll=None):
        """Look who is there now. Somebody new is matched by email address, or else by the same full name, if there is just one.

        Gusto also tells us about everybody who left, because their last hours still have to be paid. Those of them whom nobody ever matched
        only matter if they are on the payroll that this is about. Otherwise everybody who ever worked there would fill the list."""
        rows = (company._gusto("employee", "list", "--status", "all", "--all") or {}).get("employees") or []
        known = {person.uuid: person for person in self.sudo().with_context(active_test=False).search([("company_id", "=", company.id)])}
        if on_payroll is None:  # somebody only looks again: whoever is on the list stays on it
            on_payroll = {uuid for uuid, person in known.items() if person.active}
        for row in rows:
            person, left = known.pop(row["uuid"], self.sudo().browse()), bool(row.get("terminated"))
            if left and not person.employee_id and row["uuid"] not in on_payroll:
                person.active = False
                continue
            jobs = row.get("jobs") or []
            jobs = [job for job in jobs if job.get("active", True)] or (jobs if left else [])
            name = " ".join(filter(None, [row.get("preferred_first_name") or row.get("first_name"), row.get("last_name")]))
            values = {"name": name or row["uuid"], "email": row.get("work_email") or row.get("email"), "jobs": len(jobs), "left": left,
                      "active": True, "hourly": any(job.get("payment_unit") == "Hour" for job in jobs)}
            if person:
                person.write(values)
            else:
                person = self.sudo().create({**values, "uuid": row["uuid"], "company_id": company.id})
            if person.how == "open":
                names = {plain(name), plain(f"{row.get('first_name')} {row.get('last_name')}")}
                person._match(names, {plain(row.get("work_email")), plain(row.get("email"))} - {""})
        for gone in known.values():
            gone.active = False

    def _match(self, names, emails):
        taken = self.sudo().with_context(active_test=False).search([("company_id", "=", self.company_id.id), ("employee_id", "!=", False)]).employee_id
        everybody = self.env["hr.employee"].sudo().with_context(active_test=False)
        free = everybody.search([("company_id", "=", self.company_id.id), ("id", "not in", taken.ids)])
        for how, same in (("email", free.filtered(lambda one: plain(one.work_email) in emails)),
                          ("name", free.filtered(lambda one: plain(one.name) in names))):
            same = same.filtered("active") or same  # whoever left our team too still has hours to be paid
            if len(same) == 1:  # two of the same name are for a person to tell apart
                self.write({"employee_id": same.id, "how": how})
                return
