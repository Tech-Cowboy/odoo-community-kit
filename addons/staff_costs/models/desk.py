from odoo import _, api, models
from odoo.tools import format_date


class StaffDesk(models.AbstractModel):
    _inherit = "staff.desk"

    @api.model
    def _parts(self):
        costs, action = self.env["staff.cost"], "staff_costs.action_costs"

        def money(cost):
            return cost.currency_id.format(cost.amount)

        mine = costs.search([("employee_id.user_id", "=", self.env.uid), ("state", "in", ("draft", "declined"))])
        parts = super()._parts() + [{"order": 30, "name": _("Expenses to finish"), "icon": "receipt_long", "lines": [{
            "name": cost.name, "text": _("Declined: %s", cost.answer) if cost.state == "declined" else _("Not sent yet"), "late": cost.state == "declined", "side": money(cost),
            "action": action, "id": cost.id} for cost in mine]}]
        if not self.env["staff.own"]._is_manager():
            return parts

        others = [("employee_id.user_id", "!=", self.env.uid)]
        to_pay = [{
            "name": person.name, "text": _("%s expenses", len(theirs)) if len(theirs) > 1 else theirs.name, "side": currency.format(sum(theirs.mapped("amount"))),
            "action": action, "context": {"search_default_employee_id": person.id, "search_default_approved": 1},
            "button": _("Paid back"), "confirm": _("Did %(who)s get %(amount)s back?", who=person.name, amount=currency.format(sum(theirs.mapped("amount")))),
            "model": "staff.cost", "method": "action_paid", "ids": theirs.ids, "seen": {"seen_times_sent": {str(cost.id): cost.times_sent for cost in theirs}},
        } for (person, currency), theirs in costs.search([*others, ("state", "=", "approved")]).grouped(lambda cost: (cost.employee_id, cost.currency_id)).items()]
        return parts + [
            {"order": 130, "name": _("Expenses to approve"), "icon": "receipt_long", "lines": [{
                "name": cost.employee_id.name, "text": f"{cost.name}, {format_date(self.env, cost.date, date_format='MMM d')}", "side": money(cost), "action": action, "id": cost.id,
            } for cost in costs.search([*others, ("state", "=", "asked")], order="date, id")]},
            {"order": 140, "name": _("To pay back"), "icon": "payments", "lines": to_pay},
        ]

    @api.model
    def _buttons(self):
        return [{"name": _("I spent money"), "icon": "photo_camera", "action": "staff_costs.action_costs"}] + super()._buttons()
