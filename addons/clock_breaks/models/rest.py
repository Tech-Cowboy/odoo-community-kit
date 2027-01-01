from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import format_time


class ClockRest(models.Model):
    """A short break that is paid. It is only written down: whoever takes one stays clocked in, and no hours change.

    The button writes with the rights of the server. Whoever comes with rights of their own is a manager who puts something right, because
    somebody forgot to press "I'm back". That's in the form of the entry, and it leaves a note there."""
    _name = "clock.rest"
    _description = "Short Break"
    _order = "start desc"

    employee_id = fields.Many2one("hr.employee", required=True, index=True, ondelete="cascade")
    attendance_id = fields.Many2one("hr.attendance", "Work", index=True, ondelete="cascade")
    company_id = fields.Many2one(related="employee_id.company_id", store=True)
    start = fields.Datetime(required=True)
    stop = fields.Datetime()
    minutes = fields.Integer(compute="_compute_minutes", store=True)

    _one_running = models.UniqueIndex("(employee_id) WHERE stop IS NULL", "This short break is running already.")
    _forwards = models.Constraint("CHECK (stop IS NULL OR stop >= start)", "A break can't end before it starts.")

    @api.constrains("employee_id", "attendance_id")
    def _check_same_person(self):
        if any(rest.attendance_id and rest.attendance_id.employee_id != rest.employee_id for rest in self.sudo()):
            raise ValidationError(_("A short break belongs to the work of the same person."))

    @api.depends("start", "stop")
    def _compute_minutes(self):
        for rest in self:
            rest.minutes = (rest.stop - rest.start) // timedelta(minutes=1) if rest.stop else 0

    @api.depends("start")
    def _compute_display_name(self):
        for rest in self:
            rest.display_name = self.env._("Short break, %s min", rest.minutes) if rest.stop else self.env._("Short break, still running")

    def _end(self):
        self.stop = fields.Datetime.now()

    # ------------------------------------------------------------ a manager puts it right
    @api.model_create_multi
    def create(self, vals_list):
        rests = super().create(vals_list)
        if not self.env.su:
            rests._within_the_work()
        return rests

    def _within_the_work(self):
        """Nobody takes a short break next year. This isn't a constraint, because Odoo checks those with the rights of the server, and then the
        button and a manager look the same. The button always writes the time that it is."""
        now, minute = fields.Datetime.now(), timedelta(minutes=1)  # people type a time without seconds
        for rest in self.sudo().filtered("attendance_id"):
            hours = rest.attendance_id
            # Odoo cuts a long day into parts that touch. A break belongs to the first one, and can lie in all of them.
            work = next((one for one in hours._stretches(hours.employee_id, hours.check_in - minute).get(hours.employee_id.id, []) if hours.id in one.ids), None)
            start, stop = (work.start, work.stop) if work else (hours.check_in, hours.check_out)
            if rest.start < start - minute or (rest.stop or rest.start) > min(stop or now, now) + minute:
                raise ValidationError(_("A short break has to lie within the hours of its entry, and not in the future."))

    def write(self, vals):
        if "stop" in vals and not vals["stop"] and self.filtered("stop"):
            # Clearing the end would set a finished break running again: it would block that person's "I'm back" button.
            raise UserError(_("A short break that has ended can't be set running again. Delete it instead if it was a mistake."))
        before = {} if self.env.su else {rest: rest._times() for rest in self}
        done = super().write(vals)
        if not self.env.su:
            # After the write the break may belong to somebody in a company that isn't the writer's. Odoo's rules are checked again here,
            # on the record as it is now, so nobody can hang a running break on a person in another company.
            self.check_access("write")
            self._within_the_work()
        for rest, times in before.items():
            rest._note(_("%(manager)s: a short break was %(before)s, now it's %(after)s.", manager=self.env.user.name, before=times, after=rest._times()))
        return done

    @api.ondelete(at_uninstall=False)
    def _note_deleted(self):
        for rest in self if not self.env.su else []:
            rest._note(_("%(manager)s: deleted a short break, %(times)s.", manager=self.env.user.name, times=rest._times()))

    def _note(self, text):
        if self.attendance_id:
            self.attendance_id.message_post(body=text)

    def _times(self):
        zone = self.sudo().company_id._break_zone().key
        return " – ".join(format_time(self.env, moment, tz=zone, time_format="short") if moment else "…" for moment in (self.start, self.stop))
