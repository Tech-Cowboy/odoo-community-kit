from odoo import api, models


class Employee(models.Model):
    _inherit = "hr.employee"

    @api.model
    def _bridge_in(self, contact):
        """The Staff Bridge brings everybody whose contact has Staff ticked. If it is somebody we hired, connect the two."""
        result = super()._bridge_in(contact)
        employee = self._bridge_find(contact)
        applicants = self.env["hr.applicant"].sudo().with_context(from_bridge=True, active_test=False)
        hired = applicants.search([("bridge_contact", "=", contact), ("employee_id", "=", False)]) if employee else applicants
        for applicant in hired:
            applicant.employee_id = employee
            employee.job_id = employee.job_id or applicant.job_id
            applicant._message_log_with_view("hr_recruitment.applicant_hired_template", render_values={"applicant": applicant})  # Odoo's own line
        return result
