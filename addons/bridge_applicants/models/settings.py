from odoo import api, fields, models


class Settings(models.TransientModel):
    _inherit = "res.config.settings"

    bridge_jobs = fields.Char("Only these jobs", config_parameter="staff_bridge.applicant_jobs")


class Enterprise(models.AbstractModel):
    _inherit = "staff.bridge.enterprise"

    @api.model
    def _job_travels(self, name):
        """Whether applicants for this job are shared with Enterprise. An empty list means all of them, also people who applied for nothing special."""
        jobs = [job.strip().lower() for job in self._setting("applicant_jobs").split(",") if job.strip()]
        return not jobs or (name or "").strip().lower() in jobs
