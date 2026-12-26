from odoo import _, api, models


class StaffDesk(models.AbstractModel):
    _inherit = "staff.desk"

    @api.model
    def _parts(self):
        open_ones = self.env["staff.paper.sign"].search([("employee_id.user_id", "=", self.env.uid), ("state", "=", "open")])
        parts = super()._parts() + [{"order": 10, "name": _("Papers to read and sign"), "icon": "contract", "lines": [
            {"name": sign.display_name, "text": _("Read it and sign with your name"), "action": "staff_papers.action_my_papers", "id": sign.id} for sign in open_ones]}]
        if not self.env["staff.own"]._is_manager():
            return parts

        lines = []
        for paper in self.env["staff.paper"].search([("sign_ids", "!=", False)]).filtered(lambda one: one.missing or one.not_asked):
            names = paper.sign_ids._missing().employee_id.mapped("name")
            more = _(" and %s more", len(names) - 3) if len(names) > 3 else ""
            text = [_("Missing: %s", ", ".join(names[:3]) + more)] if names else []
            text += [_("%s not asked yet", paper.not_asked)] if paper.not_asked else []
            lines.append({"name": paper.display_name, "text": ". ".join(text), "side": _("%(signed)s of %(asked)s", signed=paper.signed, asked=paper.asked),
                          "action": "staff_papers.action_papers", "id": paper.id,
                          **({"button": _("Remind"), "model": "staff.paper", "method": "action_remind", "ids": paper.ids} if names else {})})
        return parts + [{"order": 120, "name": _("Papers somebody has not signed"), "icon": "contract", "lines": lines}]

    @api.model
    def _buttons(self):
        new = [{"name": _("New paper"), "icon": "contract", "action": "staff_papers.action_papers"}]
        return super()._buttons() + (new if self.env["staff.own"]._is_manager() else [])
