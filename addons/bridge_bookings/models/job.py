from odoo import api, fields, models


class Job(models.Model):
    _inherit = "staff.bridge.job"

    kind = fields.Selection(selection_add=[("booking", "Booking"), ("booking_type", "Kind of booking")], ondelete={"booking": "cascade", "booking_type": "cascade"})

    @api.model
    def _hook_kinds(self):
        return {**super()._hook_kinds(), "calendar.event": "booking"}

    def _work(self):
        bookings = self.env["staff.booking"].sudo().with_context(from_bridge=True)
        if self.kind == "booking_type":  # somebody changed what may come over: look at everything again
            return f"Compared the bookings. Different: {bookings._bridge_compare()}"
        if self.kind == "booking":
            return bookings._bridge_in(self.number) if self.direction == "in" else bookings._bridge_out(self.number)
        return super()._work()

    @api.model
    def _comparisons(self):
        def bookings():
            self.env["staff.booking.type"].sudo()._bridge_learn()
            return self.env["staff.booking"].sudo()._bridge_compare()

        return {**super()._comparisons(), "Bookings": bookings}
