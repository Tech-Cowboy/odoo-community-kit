from datetime import timedelta

from odoo import api, fields, models

from .job import GAVE_UP

SHOWN = 50


class Health(models.TransientModel):
    """One page: are both sides in step, and if not, what to do."""
    _name = "staff.bridge.health"
    _description = "Health of the Staff Bridge"

    state = fields.Selection([("good", "All is well"), ("busy", "On it"), ("bad", "Needs you")], compute="_compute_all")
    headline = fields.Char(compute="_compute_all")
    advice = fields.Char(compute="_compute_all")
    came = fields.Datetime("Last news from Enterprise", compute="_compute_all", help="The last time a webhook told us about a change.")
    went = fields.Datetime("Last change sent there", compute="_compute_all")
    reached = fields.Datetime("Last answer from Enterprise", compute="_compute_all")
    key_until = fields.Date("API key works until", compute="_compute_all")
    compared = fields.Datetime("Last comparison", compute="_compute_all")
    different = fields.Integer("Different at that time", compute="_compute_all")
    waiting = fields.Integer(compute="_compute_all")
    failed_ids = fields.Many2many("staff.bridge.job", compute="_compute_all", string="Could not be sent")
    held_ids = fields.Many2many("staff.bridge.job", compute="_compute_all", string="Held back")
    found_ids = fields.Many2many("staff.bridge.job", compute="_compute_all", string="Found by the last comparison")

    def _compute_display_name(self):
        for page in self:
            page.display_name = "Health of the bridge"

    @api.depends_context("uid")
    def _compute_all(self):
        jobs, safety = self.env["staff.bridge.job"], self.env["staff.bridge.safety"]
        time = fields.Datetime.to_datetime
        last = lambda *domain, order: jobs.search(list(domain), order=f"{order} desc", limit=1)[order]
        compared, trouble = safety._get("compared") or {}, safety._get("trouble")
        for page in self:
            page.came = last(("direction", "=", "in"), ("found", "=", False), order="create_date")
            page.went = last(("direction", "=", "out"), ("state", "=", "done"), order="write_date")
            page.reached = max(filter(None, (time(safety._get("reached")), last(("state", "=", "done"), order="write_date"))), default=False)
            page.key_until = (safety._get("key_until") or "")[:10] or False
            page.compared, page.different = time(compared.get("at")), compared.get("count", 0)
            page.waiting = jobs.search_count([("state", "=", "waiting")])
            page.failed_ids = jobs.search(GAVE_UP, limit=SHOWN)
            page.held_ids = jobs.search([("state", "=", "held")], limit=SHOWN)
            found = [("found", "=", True), ("kind", "!=", "comparison"), ("create_date", ">=", page.compared)]
            page.found_ids = jobs.search(found, limit=SHOWN) if page.different else jobs
            page.state, page.headline, page.advice = page._words(trouble)

    def _words(self, trouble):
        """(state, what is going on, what to do), the most important first."""
        params, safety = self.env["ir.config_parameter"].sudo(), self.env["staff.bridge.safety"]
        if not params.get_str("staff_bridge.url") or not params.get_str("staff_bridge.key"):
            return "bad", "Not connected yet", "Enter the address and the API key under Settings > Staff Bridge."
        if trouble and trouble["kind"] == "key":
            return "bad", "Enterprise refuses the API key", "It is wrong or has expired. Make a new one as the bridge user, and enter it under Settings > Staff Bridge. Changes wait until then."
        if trouble:
            return "bad", "Enterprise does not answer", "Changes wait until it is back. If this goes on, check the address under Settings > Staff Bridge."
        if self.held_ids:
            return "bad", f"Held back: {len(self.held_ids)} removals at once", "Nothing on this list was removed. If it was a mistake, put it right where it happened, then compare: they leave this list by themselves."
        if self.failed_ids:
            return "bad", f"Could not be sent: {len(self.failed_ids)}", "The reason is in the list. Put it right, then try again."
        if problem := safety._get("compare_problem"):
            return "bad", "The comparison did not finish", problem
        if self.compared and self.compared < fields.Datetime.now() - timedelta(hours=3):
            return "bad", "The hourly comparison has stopped", "Look for “Staff Bridge: compare both sides” under Settings > Technical > Scheduled Actions."
        if self.waiting:
            return "busy", f"On the way: {self.waiting}", "This usually takes a few seconds. A removal waits a minute or two first."
        if not self.compared:
            return "busy", "Not compared yet", "Click “Compare both sides” once. After that it happens every hour."
        return "good", "Both sides are in step", False

    # ------------------------------------------------------------ buttons
    @api.model
    def _open(self):
        return {**self.env["ir.actions.act_window"]._for_xml_id("bridge_safety.action_health"), "target": "main"}

    def action_check(self):
        """Ask Enterprise something, and knock at our own door."""
        jobs, safety = self.env["staff.bridge.job"], self.env["staff.bridge.safety"].sudo()
        jobs.check_access("write")
        problems = [text for text in (safety._reach(), safety._door()) if text]
        return jobs._say(" ".join(problems) or "Enterprise answers, and our own address does too.", "danger" if problems else "success", self._open())

    def action_compare(self):
        answer = self.env["staff.bridge.job"].action_compare()
        answer["params"]["next"] = self._open()
        return answer

    def action_try_again(self):
        self.env["staff.bridge.job"].search(GAVE_UP).action_try_again()
        return self._open()

    def action_yes(self):
        self.env["staff.bridge.job"].search([("state", "=", "held")]).action_yes()
        return self._open()

    def action_refresh(self):
        return self._open()
