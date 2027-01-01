"""The budget of an event: what was planned, what it really was, and what is still to pay. This is no accounting, nothing is booked anywhere."""

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class EventPlanCost(models.Model):
    _name = "event.plan.cost"
    _description = "Line in the budget of an event"
    _order = "event_id, kind, id"

    event_id = fields.Many2one("event.event", "Event", required=True, index=True, ondelete="cascade")
    name = fields.Char("What", required=True, copy=True)
    kind = fields.Selection([("cost", "We pay"), ("income", "We get")], "Direction", default="cost", required=True)
    planned = fields.Monetary("Planned")
    real = fields.Monetary("Real", help="What it really was, as soon as you know it.")
    real_known = fields.Boolean("Real amount is known", help="Somebody typed it in. That may also be 0: they play for free.")
    paid = fields.Boolean("Paid", help="For income: the money is here.")
    partner_id = fields.Many2one("event.plan.partner", "Partner", index=True, ondelete="set null", domain="[('event_id', '=', event_id)]")
    currency_id = fields.Many2one("res.currency", compute="_compute_currency_id")

    _not_below_zero = models.Constraint("CHECK(planned >= 0 AND real >= 0)", "Amounts can't be below zero. For money that comes in, choose \"We get\".")

    @api.depends("event_id.company_id")
    @api.depends_context("company")
    def _compute_currency_id(self):
        for line in self:
            line.currency_id = (line.event_id.company_id or self.env.company).currency_id

    @api.constrains("partner_id", "event_id")
    def _check_partner(self):
        for line in self:
            if line.partner_id and line.partner_id.event_id != line.event_id:
                raise ValidationError(_("This partner belongs to another event."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._may_change_event(vals)
        return super().create([self.browse()._with_real(vals) for vals in vals_list])

    def write(self, vals):
        self._may_change_event(vals)
        if not {"real", "real_known", "paid"} & set(vals):
            return super().write(vals)
        for line in self:
            super(EventPlanCost, line).write(line._with_real(vals))
        return True

    def _with_real(self, vals):
        """Whoever ticks "paid" without typing a real amount means: it was what we planned. When the tick goes, so does the amount it filled in.

        Called on a line that is changed, or on none for a new one. The form sends an empty amount as 0, so on a new line, and together with the
        tick, 0 means "not typed". Everywhere else 0 is an amount.
        """
        known = vals.get("real_known", bool(vals.get("real")) or bool(self) and not vals.get("paid") if "real" in vals else self.real_known)
        paid = vals.get("paid", self.paid)
        vals = dict(vals, real_known=known)
        if not known and ("real" in vals or paid != self.paid):
            vals["real"] = vals.get("planned", self.planned) if paid else 0
        return vals

    @api.model
    def _may_change_event(self, vals):
        """A line may only be put on an event you are allowed to change: never moved into another company's event from the outside."""
        if vals.get("event_id"):
            self.env["event.event"].browse(vals["event_id"]).check_access("write")

    def _counts(self):
        """The amount to reckon with today: the real one as soon as there is one, before that the planned one."""
        return self.real if self._has_real() else self.planned

    def _has_real(self):
        self.ensure_one()
        return bool(self.real_known or self.paid or self.real)
