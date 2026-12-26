from odoo import api, fields, models

from odoo.addons.staff_bridge.models.enterprise import EnterpriseError


class StaffBookingType(models.Model):
    """The kinds of appointments in Enterprise. Nothing comes over before somebody ticks it here:
    an interview or a doctor's visit is an appointment as well, and not for everybody's eyes."""
    _name = "staff.booking.type"
    _inherit = "bridge.guard"
    _description = "Kind of Booking"
    _order = "name, id"

    name = fields.Char(required=True, readonly=True)
    show = fields.Boolean("Show to staff")
    with_contact = fields.Boolean("With phone and email", help="Phone number and email address of whoever booked.")
    with_answers = fields.Boolean("With answers", help="What people filled in when they booked.")
    bridge_type = fields.Integer("Number in Enterprise", readonly=True, copy=False)

    _type_once = models.UniqueIndex("(bridge_type) WHERE bridge_type > 0")

    def write(self, vals):
        result = super().write(vals)
        if {"show", "with_contact", "with_answers"} & set(vals):
            # What is no longer wanted goes right away, also when Enterprise can't be reached.
            bookings = self.env["staff.booking"].sudo().with_context(from_bridge=True)
            bookings.search([("type_id", "in", self.filtered(lambda kind: not kind.show).ids)]).unlink()
            bookings.search([("type_id", "in", self.filtered(lambda kind: not kind.with_contact).ids)]).write({"phone": False, "email": False})
            bookings.search([("type_id", "in", self.filtered(lambda kind: not kind.with_answers).ids)]).write({"answers": False})
            for kind in self:
                self.env["staff.bridge.job"].sudo()._add_work("in", "booking_type", kind.bridge_type)
        return result

    @api.model
    def _bridge_learn(self):
        """The bridge user can't open every kind. Those that are in use show up on their bookings."""
        there = self.env["staff.bridge.enterprise"]
        names = {row["id"]: row["name"] for row in there._ask("appointment.type", "search_read", domain=[], fields=["name"])}
        used = there._ask("calendar.event", "formatted_read_group", domain=[("appointment_type_id", "!=", False)], groupby=["appointment_type_id"], aggregates=["__count"])
        names.update(dict(row["appointment_type_id"] for row in used))
        known = {kind.bridge_type: kind for kind in self.search([])}
        for number, name in names.items():
            if number not in known:
                self.create({"name": name, "bridge_type": number})
            elif known[number].name != name:
                known[number].name = name
        return len(names)

    def action_learn(self):
        self.check_access("write")
        try:
            message, kind = f"{self.sudo()._bridge_learn()} kinds found in Enterprise.", "success"
        except EnterpriseError as error:
            message, kind = str(error), "danger"
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {"title": "Bookings", "message": message, "type": kind, "next": {"type": "ir.actions.client", "tag": "soft_reload"}},
        }
