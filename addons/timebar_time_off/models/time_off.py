from collections import defaultdict

from odoo import _, api, models


class Base(models.AbstractModel):
    _inherit = "base"

    @api.model
    def _timebar_unavailable(self, name, ids, start, stop):
        """Shade approved days off wherever the rows are employees or users. Only what the reader may see, and never the reason."""
        found = super()._timebar_unavailable(name, ids, start, stop)
        field = self._fields.get(name)
        comodel = field and field.relational and field.comodel_name
        if comodel not in ("hr.employee", "res.users") or not self.env["hr.leave"].has_access("read"):
            return found
        who, days = "employee_id" if comodel == "hr.employee" else "user_id", defaultdict(list, found)
        for leave in self.env["hr.leave"].search([("state", "=", "validate"), (who, "in", ids), ("date_from", "<", stop), ("date_to", ">", start)]):
            days[leave[who].id].append({"start": leave.date_from, "stop": leave.date_to, "name": _("Time off")})
        return dict(days)


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    @api.model
    def _timebar_everybody(self):
        return self.search([("company_id", "in", self.env.companies.ids)]).ids if self.has_access("read") else []

    def _timebar_about(self):
        about = super()._timebar_about()
        for person in self:
            about.setdefault(person.id, {})["sub"] = person.job_title or ""
        return about
