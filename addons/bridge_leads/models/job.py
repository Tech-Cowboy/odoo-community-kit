from odoo import api, fields, models


class Job(models.Model):
    _inherit = "staff.bridge.job"

    kind = fields.Selection(
        selection_add=[
            ("lead", "Lead"), ("lead_gone", "Deleted lead"), ("lead_message", "Message at a lead"),
            ("lead_todo", "Follow-up at a lead"), ("lead_todo_gone", "Follow-up taken off")],
        ondelete={kind: "cascade" for kind in ("lead", "lead_gone", "lead_message", "lead_todo", "lead_todo_gone")})

    @api.model
    def _hook_kinds(self):
        return {**super()._hook_kinds(), "crm.lead": "lead"}

    @api.model
    def _hook_jobs(self, model):
        kinds = {"mail.message": ["lead_message"], "mail.activity": ["lead_todo"]}
        return super()._hook_jobs(model) + kinds.get(model, [])

    def _work(self):
        # Nobody gets an email because the bridge wrote something: whoever has a login in Enterprise has heard about it from there.
        quiet = {"from_bridge": True, "active_test": False, "lang": None, "mail_create_nosubscribe": True, "mail_auto_subscribe_no_notify": True}
        # The Safety net counts what is removed. A follow-up that is done or taken off is everyday work, so those don't count (bridge_ended).
        leads, todos = self.env["crm.lead"].sudo().with_context(**quiet), self.env["mail.activity"].sudo().with_context(**quiet, bridge_ended=True)
        if self.kind == "lead":
            return leads._bridge_in(self.number) if self.direction == "in" else leads._bridge_out(self.number)
        if self.kind == "lead_gone":
            return leads._bridge_archive_there(self.number)
        if self.kind == "lead_message":
            return leads._bridge_talk_in(self.number) if self.direction == "in" else leads._bridge_talk_out(self.number)
        if self.kind == "lead_todo":
            return todos._bridge_in(self.number) if self.direction == "in" else todos._bridge_out(self.number)
        if self.kind == "lead_todo_gone":
            return todos._bridge_take_off_there(self.number)
        return super()._work()

    @api.model
    def _comparisons(self):
        return {**super()._comparisons(), "Leads": self.env["crm.lead"].sudo().with_context(active_test=False, lang=None)._bridge_compare}
