from odoo import api, fields, models
from odoo.exceptions import UserError


class StaffShift(models.Model):
    _name = "staff.shift"
    _inherit = ["staff.shift", "week.planned"]

    employee_ids = fields.Many2many(context={"active_test": False})  # a week that is over still shows who worked then

    def action_take(self):
        """The week schedule knows what else somebody has on at that time."""
        me, week = self._mine("can_take"), self.env["week.schedule"]
        for row in week._taken(me, self.start, self.stop)[me.id]:
            if row["start"] < self.stop and row["stop"] > self.start:
                raise UserError("You are off at that time." if row["kind"] == "off" else "You have asked for time off at that time." if row["kind"] == "asked"
                                else f"You already have {row['what']} at that time, {week._hours_text(row['start'], row['stop'])}.")
        done = super().action_take()
        self._knows(me)
        return done

    def action_drop(self):
        me = self._mine("can_drop")
        done = super().action_drop()
        self._knows(me)
        return done


class WeekSchedule(models.AbstractModel):
    _inherit = "week.schedule"

    @api.model
    def _shift_model(self):
        return "staff.shift"

    def _to_copy(self):
        """What Enterprise planned is planned again over there."""
        return [*super()._to_copy(), ("planned", "=", False)]


class WeekUsual(models.Model):
    _inherit = "week.usual"

    def _fill(self):
        """Every shift made here is entered in Enterprise, and that belongs to one company. The usual week of another one stays out of it."""
        company = self.env["res.users"]._bridge_company()
        return super(WeekUsual, self.filtered(lambda one: one.sudo().employee_id.company_id == company))._fill()
