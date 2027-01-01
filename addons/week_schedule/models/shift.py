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
    clock = fields.Char(compute="_compute_clock")  # by which the page shows it, see static/src/clock.js
    copied_from = fields.Integer(readonly=True, copy=False, index="btree_not_null")  # the shift of the week before that this one repeats
    company_id = fields.Many2one("res.company", "Company", compute="_compute_company", store=True, readonly=False, precompute=True, required=True, index=True)

    @api.depends_context("uid", "company", "tz")
    def _compute_clock(self):
        self.clock = self.env["week.schedule"].clock()

    @api.depends("employee_ids")
    def _compute_company(self):
        """That of the people on it. With nobody on it yet, the one it was made for."""
        for shift in self:
            companies = shift.sudo().employee_ids.company_id
            if not shift.company_id or companies and shift.company_id not in companies:
                shift.company_id = companies[:1] or shift.sudo().create_uid.company_id or self.env.company

    @api.constrains("employee_ids")  # and company_id in write(). Here it would stop an update, which fills that in for every old shift.
    def _check_company_of_people(self):
        for shift in self if not self.env.context.get("from_usual") else ():
            for person in shift.employee_ids.filtered(lambda one: one.company_id != shift.company_id):
                raise ValidationError(_("%(who)s works for %(other)s, and %(shift)s is a shift of %(company)s.",
                                        who=person.name, other=person.company_id.name, shift=shift.name, company=shift.company_id.name))

    def write(self, vals):
        result = super().write(vals)
        if {"employee_ids", "company_id"} & set(vals):
            self.check_access("write")  # nobody moves a shift into a company that isn't theirs
        if "company_id" in vals:
            self.sudo()._check_company_of_people()
        if "employee_ids" in vals:  # whoever is put back by a manager did not sign up for it
            for shift in self.sudo().filtered(lambda one: one.taken_ids - one.employee_ids):
                shift.taken_ids &= shift.employee_ids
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
    # Without the bypass, a shift would look to staff as if nobody was on it: only HR may read employee records. Whoever has left stays on the
    # shifts of the past, and is taken off those ahead, see _off_the_schedule.
    employee_ids = fields.Many2many("hr.employee", string="On this shift", bypass_search_access=True, context={"active_test": False})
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
        now = fields.Datetime.now()
        for shift in self:
            me = shift._me()
            ahead, on_it = bool(me and shift.start and shift.start > now), me in shift.sudo().employee_ids
            shift.can_take = ahead and shift.is_open and shift.open_spots > 0 and not on_it
            shift.can_drop = ahead and on_it and me in shift.sudo().taken_ids

    @api.constrains("employee_ids", "needed")
    def _check_spots(self):
        for shift in self:
            if len(shift.employee_ids) > shift.needed:
                raise ValidationError(_("%s is full. Raise “People needed” first.", shift.name))

    # ------------------------------------------------------------ what staff do themselves
    def _me(self):
        """The reader as an employee of the company whose shift this is."""
        return self.env.user.sudo().with_company(self.company_id).employee_id

    def _mine(self, allowed):
        """Two people taking the last spot: the database lets one through, and Odoo asks again for the other."""
        self.ensure_one()
        if not self[allowed]:
            raise UserError(_("This shift can't be changed any more. Ask your manager."))
        return self._me()

    def action_take(self):
        me, week = self._mine("can_take"), self.env["week.schedule"].with_company(self.company_id)
        for row in week._clash(week._taken(me, self.start, self.stop)[me.id], self.start, self.stop, self.id):
            raise UserError(_("You are off at that time.") if row["kind"] == "off" else _("You have asked for time off at that time.") if row["kind"] == "asked"
                            else _("You already have %(shift)s at that time, %(when)s.", shift=row["what"], when=week._hours_text(row["start"], row["stop"])))
        self.sudo().write({"employee_ids": [(4, me.id)], "taken_ids": [(4, me.id)]})
        self._knows(me)

    def action_drop(self):
        me = self._mine("can_drop")
        self.sudo().write({"employee_ids": [(3, me.id)], "taken_ids": [(3, me.id)]})
        self._knows(me)


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    def write(self, vals):
        if vals.get("active") is False:
            self._off_the_schedule()
        elif vals.get("company_id"):
            self.filtered(lambda one: one.company_id.id != vals["company_id"])._off_the_schedule()
        return super().write(vals)

    def unlink(self):
        self._off_the_schedule()
        return super().unlink()

    def _off_the_schedule(self):
        """Whoever leaves is taken off the coming shifts. They stay, as shifts that need somebody."""
        shifts = self.env["week.schedule"]._shifts().with_context(active_test=False)
        for shift in shifts.search([("start", ">", fields.Datetime.now()), ("employee_ids", "in", self.ids)]):
            shift.write({"employee_ids": [(3, person.id) for person in shift.employee_ids & self]})

    @api.model
    def _timebar_everybody(self):
        return self.search([("company_id", "in", self.env.companies.ids)]).ids if self.has_access("read") else []

    def _timebar_about(self):
        about = super()._timebar_about()
        for person in self:
            # The public picture: staff may not open employee records.
            about.setdefault(person.id, {}).update(sub=person.job_title or "", picture=f"/web/image/hr.employee.public/{person.id}/avatar_128")
        return about
