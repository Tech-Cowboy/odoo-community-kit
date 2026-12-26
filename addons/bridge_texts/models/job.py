from odoo import api, fields, models


class Job(models.Model):
    _inherit = "staff.bridge.job"

    kind = fields.Selection(selection_add=[("text", "Text"), ("text_stop", "STOP list")], ondelete={"text": "cascade", "text_stop": "cascade"})

    @api.model
    def _hook_kinds(self):
        return {**super()._hook_kinds(), "sms.sms": "text", "phone.blacklist": "text_stop"}

    def _work(self):
        texts = self.env["staff.text"].sudo()
        if self.kind == "text_stop":
            return texts._bridge_stop(self.number)
        if self.kind == "text":
            return texts._bridge_in(self.number) if self.direction == "in" else texts._bridge_out(self.number)
        return super()._work()

    def _run(self):
        """If it did not work, whoever wrote the text wants to know why, and not only whoever reads the queue."""
        super()._run()
        if self.kind == "text" and self.direction == "out" and self.state != "done":
            text = self.env["staff.text"].sudo().browse(self.number).exists()
            if text.state == "waiting":
                text._end("failed" if self.state == "failed" else "waiting", self.result)

    @api.model
    def _comparisons(self):
        return {**super()._comparisons(), "Texts": self.env["staff.text"].sudo()._bridge_compare}
