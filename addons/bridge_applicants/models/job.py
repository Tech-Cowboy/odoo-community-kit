from odoo import _, api, fields, models
from odoo.tools.sql import escape_like_value

from .talk import TALK

KINDS = {
    "applicant": "Applicant",
    "applicant_message": "Message about an applicant",
    "applicant_gone": "Deleted applicant",
    "applicant_file_gone": "Deleted file of an applicant",
    "applicant_check": "Comparison of applicants",
}


class Job(models.Model):
    _inherit = "staff.bridge.job"

    kind = fields.Selection(selection_add=list(KINDS.items()), ondelete=dict.fromkeys(KINDS, "cascade"))

    @api.model
    def _hook_kinds(self):
        return {**super()._hook_kinds(), "hr.applicant": "applicant"}

    @api.model
    def _hook_jobs(self, model):
        return super()._hook_jobs(model) + (["applicant_message"] if model == "mail.message" else [])

    def _work(self):
        applicants = self.env["hr.applicant"].sudo().with_context(from_bridge=True, active_test=False)
        ask = self.env["staff.bridge.enterprise"]._ask
        if self.kind == "applicant":
            return applicants._bridge_in(self.number) if self.direction == "in" else applicants._bridge_out(self.number)
        if self.kind == "applicant_message":
            if self.direction == "out":
                return applicants._bridge_talk_out(self.number)
            rows = ask("mail.message", "search_read", domain=[*TALK, ("id", "=", self.number)], fields=["res_id"])
            return applicants._bridge_in(rows[0]["res_id"]) if rows else _("Nothing that somebody wrote")
        if self.kind == "applicant_gone":
            return applicants._bridge_delete_there("hr.applicant", self.number)
        if self.kind == "applicant_file_gone":
            if applicants.env["ir.attachment"].search_count([("bridge_file", "=", self.number)], limit=1):
                return _("The same file is still in use here")
            return applicants._bridge_delete_there("ir.attachment", self.number)
        if self.kind == "applicant_check":  # somebody read what was wrong, and pressed Try again
            return _("%s different, now in the queue", applicants._bridge_compare(sure=self.number))
        return super()._work()

    @api.model
    def _comparisons(self):
        applicants = self.env["hr.applicant"].sudo().with_context(from_bridge=True, active_test=False)
        return {**super()._comparisons(), "Applicants": applicants._bridge_compare}

    @api.model
    def _bridge_stop(self, text="", count=0):
        """Something that a person has to look at. It stands in the queue under “Needs attention”, once, and gets a new line, because the newest are on top.
        Without a text all is well again, and then the old line doesn't need anybody any more."""
        old = self.search([("kind", "=", "applicant_check"), ("state", "=", "failed")])
        same = old.filtered(lambda line: line.result == text)
        (old - same).write({"state": "done", "result": _("Compared again since")})
        if text and not same:
            self.create({"direction": "in", "kind": "applicant_check", "contact": 0, "number": count, "state": "failed", "result": text})

    @api.model
    def _forget(self, names):
        """Somebody was deleted. Then the list of what was sent doesn't need to know their name any more."""
        for name in names:
            about = [("kind", "in", ["applicant", "applicant_message"]), ("result", "=like", f"{escape_like_value(name)}.%")]
            self.search(about).result = _("Deleted since")
