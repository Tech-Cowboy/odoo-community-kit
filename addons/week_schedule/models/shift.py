from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

BY_HAND = {"name", "note", "start", "stop", "needed", "employee_ids"}


class WeekPlanned(models.AbstractModel):
    """What a shift needs for the usual week. Put it on a shift model of your own, and name that model in week.schedule, _shift_model."""
    _name = "week.planned"
    _description = "Can Come From the Usual Week"

    usual_id = fields.Many2one("week.usual", "From the usual week", readonly=True, copy=False, index="btree_not_null", ondelete="set null", groups="hr.group_hr_user")
    usual_day = fields.Date(readonly=True, copy=False)  # the day it was made for; it may have been moved since
    by_hand = fields.Boolean("Changed by hand", readonly=True, copy=False)  # the usual week leaves it alone from then on

    def write(self, vals):
        result = super().write(vals)
        if BY_HAND & set(vals) and not self.env.context.get("from_usual"):
            self.sudo().filtered(lambda one: one.usual_id and not one.by_hand).by_hand = True
        return result

    def unlink(self):
        if not self.env.context.get("from_usual"):
            for shift in self.sudo().filtered("usual_id"):  # or the next night brings it back
                shift.usual_id.left_out = sorted({*(shift.usual_id.left_out or []), str(shift.usual_day)})
        return super().unlink()

    # ------------------------------------------------------------ the rows of the timeline
    def _timebar_keys(self, name):
        """What still needs somebody is in the row "Nobody yet" as well, to be dragged to a person from there."""
        keys = super()._timebar_keys(name)
        if name == "employee_ids":
            for shift in self.filtered(lambda one: one.open_spots and one.employee_ids):
                keys[shift.id] = [False, *(key for key in keys[shift.id] if key)]
        return keys

    @api.model
    def _timebar_all_keys(self, name):
        keys = super()._timebar_all_keys(name)
        return [False, *(key for key in keys if key)] if name == "employee_ids" else keys


class WeekShift(models.Model):
    _name = "week.shift"
    _inherit = "week.planned"
    _description = "Shift"
    _order = "start, id"

    name = fields.Char("Role", required=True)
    note = fields.Char()
    start = fields.Datetime(required=True)
    stop = fields.Datetime("End", required=True)
    needed = fields.Integer("People needed", default=1, required=True)
    # Without the bypass, a shift would look to staff as if nobody was on it: only HR may read employee records.
    employee_ids = fields.Many2many("hr.employee", string="On this shift", bypass_search_access=True)
    taken_ids = fields.Many2many("hr.employee", "week_shift_taken_rel", copy=False, readonly=True, bypass_search_access=True)  # who signed up themselves
    open_spots = fields.Integer(compute="_compute_open_spots", store=True)
    is_open = fields.Boolean("Staff may sign up")
    can_take = fields.Boolean(compute="_compute_mine")
    can_drop = fields.Boolean(compute="_compute_mine")
    color = fields.Integer(compute="_compute_color")

    _times = models.Constraint("CHECK (stop > start)", "A shift has to end after it starts.")
    _people = models.Constraint("CHECK (needed > 0)", "A shift needs at least one person.")

    @api.depends("needed", "employee_ids")
    def _compute_open_spots(self):
        for shift in self:
            shift.open_spots = max(shift.needed - len(shift.employee_ids), 0)

    @api.depends("name")
    def _compute_color(self):
        for shift in self:
            shift.color = self.env["week.schedule"]._color(shift.name)

    @api.depends("employee_ids", "taken_ids", "is_open", "open_spots", "start")
    @api.depends_context("uid")
    def _compute_mine(self):
        me, now = self.env.user.sudo().employee_id, fields.Datetime.now()
        for shift in self:
            ahead, on_it = bool(me and shift.start and shift.start > now), me in shift.sudo().employee_ids
            shift.can_take = ahead and shift.is_open and shift.open_spots > 0 and not on_it
            shift.can_drop = ahead and on_it and me in shift.sudo().taken_ids

    @api.constrains("employee_ids", "needed")
    def _check_spots(self):
        for shift in self:
            if len(shift.employee_ids) > shift.needed:
                raise ValidationError(_("%s is full. Raise “People needed” first.", shift.name))

    # ------------------------------------------------------------ what staff do themselves
    def _mine(self, allowed):
        """Two people taking the last spot: the database lets one through, and Odoo asks again for the other."""
        self.ensure_one()
        if not self[allowed]:
            raise UserError(_("This shift can't be changed any more. Ask your manager."))
        return self.env.user.sudo().employee_id

    def action_take(self):
        me = self._mine("can_take")
        self.sudo().write({"employee_ids": [(4, me.id)], "taken_ids": [(4, me.id)]})

    def action_drop(self):
        me = self._mine("can_drop")
        self.sudo().write({"employee_ids": [(3, me.id)], "taken_ids": [(3, me.id)]})


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    @api.model
    def _timebar_everybody(self):
        return self.search([("company_id", "in", self.env.companies.ids)]).ids if self.has_access("read") else []

    def _timebar_about(self):
        about = super()._timebar_about()
        for person in self:
            # The public picture: staff may not open employee records.
            about.setdefault(person.id, {}).update(sub=person.job_title or "", picture=f"/web/image/hr.employee.public/{person.id}/avatar_128")
        return about
