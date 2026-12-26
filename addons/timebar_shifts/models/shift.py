from odoo import api, models


class StaffShift(models.Model):
    _inherit = "staff.shift"

    def _timebar_keys(self, name):
        """What still needs somebody is in the row "Nobody yet" as well, to be dragged to a person from there."""
        keys = super()._timebar_keys(name)
        if name == "employee_ids":
            for shift in self.filtered(lambda one: one.open_spots and one.employee_ids):
                keys[shift.id] = [False, *(key for key in keys[shift.id] if key)]
        return keys

    @api.model
    def _timebar_all_keys(self, name):
        keys = super()._timebar_all_keys(name)
        return [False, *(key for key in keys if key)] if name == "employee_ids" else keys


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    @api.model
    def _timebar_everybody(self):
        return self.search([("company_id", "in", self.env.companies.ids)]).ids if self.has_access("read") else []

    def _timebar_about(self):
        about = super()._timebar_about()
        for person in self:
            # The public picture: staff may not open employee records.
            about.setdefault(person.id, {}).update(sub=person.job_title or "", picture=f"/web/image/hr.employee.public/{person.id}/avatar_128")
        return about
