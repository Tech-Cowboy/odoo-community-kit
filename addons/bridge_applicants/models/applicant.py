"""Job applicants, both ways.

People apply in Enterprise, on the website for example. They show up here in Recruitment, with their resume, and whoever hires works here:
notes, stars, stages, refusing, hiring. Every change goes back. All emails to them are sent by Enterprise, so nobody gets the same one twice."""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .links import SHARED

RECRUITER = "hr_recruitment.group_hr_recruitment_user"


class Applicant(models.Model):
    _name = "hr.applicant"
    _inherit = ["hr.applicant", "bridge.guard"]

    bridge_on = fields.Boolean("Also in Enterprise", copy=False, readonly=True)
    bridge_number = fields.Integer("Applicant in Enterprise", copy=False, readonly=True)
    bridge_from_there = fields.Boolean("Applied in Enterprise", copy=False, readonly=True)
    bridge_agreed = fields.Json(copy=False, groups=RECRUITER)  # {field: [theirs, ours]} when both sides last agreed
    bridge_refuse_email = fields.Boolean(copy=False, readonly=True)  # refused here: may Enterprise write to them about it?
    bridge_hire = fields.Boolean("Hired here", copy=False, readonly=True)
    bridge_contact = fields.Integer("Contact in Enterprise", copy=False, readonly=True)  # known once they are hired

    _bridge_number_once = models.UniqueIndex("(bridge_number) WHERE bridge_number > 0")

    # ------------------------------------------------------------ something changed here: tell Enterprise
    def _prepare_create_values(self, vals_list):
        """Who travels, the bridge says, not whoever fills in the form. At this point Odoo has checked what they may write, and nobody got an email yet.
        Only new ones travel. Those who were here before this package stay here: nobody should hear today that an application of last year arrived."""
        ready, there = super()._prepare_create_values(vals_list), self.env["staff.bridge.enterprise"]
        if not self.env.context.get("from_bridge") and there._setting("key"):
            for vals in ready:
                job = self.env["hr.job"].sudo().browse(vals.get("job_id") or [])
                pools = self.new({"talent_pool_ids": vals.get("talent_pool_ids")}).talent_pool_ids  # Duplicate passes an empty list of commands
                ours = job.company_id <= self.env["res.users"]._bridge_company()  # the jobs of another company are none of Enterprise's business
                vals["bridge_on"] = not pools and ours and there._job_travels(job.name)
        return ready

    @api.model_create_multi
    def create(self, vals_list):
        applicants = super().create(vals_list)
        if not self.env.context.get("from_bridge"):
            applicants._bridge_tell()
        return applicants

    def write(self, vals):
        result = super().write(vals)
        if not self.env.context.get("from_bridge") and {*SHARED, "bridge_hire"} & set(vals):
            self._bridge_tell()
        return result

    def unlink(self):
        """Their files and the conversation go with them, and so does their name in the queue."""
        shared, jobs = self.sudo().filtered("bridge_on"), self.env["staff.bridge.job"].sudo()
        names, numbers = shared.mapped("partner_name"), shared.filtered("bridge_number").mapped("bridge_number")
        result = super().unlink()
        jobs._forget(names)
        if not self.env.context.get("from_bridge"):
            for number in numbers:
                jobs._add_work("out", "applicant_gone", number)
        return result

    @api.ondelete(at_uninstall=False)
    def _keep_theirs(self):
        if not self.env.context.get("from_bridge") and any(applicant.bridge_from_there for applicant in self):
            raise UserError(_("This person applied in Enterprise. Delete the application there, and it disappears here as well."))

    def _bridge_tell(self):
        for applicant in self.sudo().filtered("bridge_on"):
            self.env["staff.bridge.job"].sudo()._add_work("out", "applicant", applicant.id)

    # ------------------------------------------------------------ hired
    def action_hire(self):
        """To the hired stage, and onto the staff list. In Enterprise they stay a contact: the queue ticks Staff there, and the Staff Bridge
        brings them back as an employee. No employee is made in Enterprise."""
        self._check_interviewer_access()
        self.check_access("write")
        for applicant in self:
            stages = self.env["hr.recruitment.stage"].search([("hired_stage", "=", True), ("job_ids", "in", [False, applicant.job_id.id])])
            if not stages:
                raise UserError(_("No stage is marked as the hired one. Do that first, under Recruitment > Configuration > Stages."))
            if not applicant.stage_id.hired_stage:
                applicant.stage_id = stages[0]
            applicant.sudo().bridge_hire = True

    # ------------------------------------------------------------ who writes to them
    def _track_template_parameters(self, tracked_fields):
        """A stage can have an email that is sent when somebody gets there. For those who are also in Enterprise, the stage there sends its own."""
        found = super()._track_template_parameters(tracked_fields)
        if self[:1].bridge_on:
            found.pop("stage_id", None)
        return found
