"""Partners of an event: who sponsors, delivers, plays or helps, and where it stands. Phone numbers stay in here, the page for the day never shows them."""

from odoo import api, fields, models


class EventPlanPartner(models.Model):
    _name = "event.plan.partner"
    _description = "Partner of an event"
    _order = "event_id, id"

    event_id = fields.Many2one("event.event", "Event", required=True, index=True, ondelete="cascade")
    name = fields.Char("Partner", required=True, copy=True)  # without this Odoo writes "(copy)" behind it
    role = fields.Selection([
        ("sponsor", "Sponsor"), ("supplier", "Supplier"), ("stage", "Music or speaker"), ("helper", "Helper"), ("other", "Something else"),
    ], "What they are", default="supplier", required=True)
    state = fields.Selection([("ask", "To ask"), ("asked", "Asked"), ("agreed", "Agreed"), ("no", "Said no")], "Where it stands", default="ask", required=True)
    person = fields.Char("Whom to call")
    phone = fields.Char("Phone")
    email = fields.Char("Email")
    follow_up = fields.Date("When to get back to them")
    brings = fields.Char("What they bring")
    note = fields.Text("Notes")
    cost_ids = fields.One2many("event.plan.cost", "partner_id", "In the budget")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("event_id"):
                self.env["event.event"].browse(vals["event_id"]).check_access("write")
        return super().create(vals_list)

    def write(self, vals):
        # A partner belongs to an event you can change: nobody adds one to another company's event from the outside.
        if vals.get("event_id"):
            self.env["event.event"].browse(vals["event_id"]).check_access("write")
        return super().write(vals)
