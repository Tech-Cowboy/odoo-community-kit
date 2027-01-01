"""What is kept about clocking in and out, and who may type in hours by hand."""
import re

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_date, format_time

WHERE = [("here", "At work"), ("anywhere", "May clock in anywhere"), ("unasked", "Not asked")]
# What only the clock knows. Nobody types that in, also not somebody who may type in their own hours.
FROM_THE_CLOCK = {"said", "said_note", "said_by_id", "said_told", "source_attendance_id"} | {f"{side}_{name}" for side in ("in", "out") for name in ("mode", "where", "place_id", "meters")}


def clock_time(env, moment, tz):
    """"9:00 AM", without the zero that Odoo puts in front of it."""
    return re.sub(r"^0(?=\d)", "", format_time(env, moment, tz=tz, time_format="short"))


class HrAttendance(models.Model):
    _inherit = "hr.attendance"

    in_where = fields.Selection(WHERE, readonly=True)
    in_place_id = fields.Many2one("clock.place", "Clocked in at", readonly=True, groups="hr_attendance.group_hr_attendance_officer")
    in_meters = fields.Integer("Meters away, coming", readonly=True, aggregator=None)
    out_where = fields.Selection(WHERE, readonly=True)
    out_place_id = fields.Many2one("clock.place", "Clocked out at", readonly=True, groups="hr_attendance.group_hr_attendance_officer")
    out_meters = fields.Integer("Meters away, leaving", readonly=True, aggregator=None)
    in_words = fields.Char("Clocked in", compute="_compute_words")
    out_words = fields.Char("Clocked out", compute="_compute_words")
    said = fields.Boolean("Said afterwards", readonly=True, help="They forgot the clock and said when they came or left.")
    said_note = fields.Char("What they said", readonly=True)
    said_by_id = fields.Many2one("res.users", "Who answered", readonly=True, copy=False)
    said_told = fields.Datetime("When they heard the answer", readonly=True, copy=False)

    @api.depends("check_out", "said", "source_attendance_id", *(f"{side}_{name}" for side in ("in", "out") for name in ("mode", "where", "place_id", "meters")))
    def _compute_words(self):
        for hours in self:
            hours.in_words, hours.out_words = hours.sudo()._words("in"), hours.check_out and hours.sudo()._words("out")

    def _first_part(self):
        """Odoo cuts a long day in two, the hours of the schedule and the overtime, and with a rule for the week it cuts a part once more.
        This is the part that somebody clocked in for. Managers can point hours at any others: that may lead in a circle, or to what a
        colleague did, so it only goes on to parts it hasn't seen yet, of the same person."""
        parts = self
        while before := (parts[-1:].source_attendance_id - parts).filtered(lambda part: part.employee_id == self.employee_id):
            parts += before
        return parts[-1:]

    def _cut_off(self):
        """What Odoo cut off from these hours, and then from that. Of the same person only, as above."""
        parts = self.browse()
        while more := (self | parts).overtime_attendance_ids.filtered(lambda part: part.employee_id == part.source_attendance_id.employee_id) - self - parts:
            parts |= more
        return parts

    def _words(self, side):
        """Where somebody clocked in or out, as far as it is known: "Juniper Lane Nursery, 40 feet". Nobody typed in the overtime that Odoo
        cut off, so it says the same as the first part of that day."""
        first = self._first_part()
        mode, where, place, meters = (first[f"{side}_{name}"] for name in ("mode", "where", "place_id", "meters"))
        if mode == "manual":
            return _("Said by them") if first.said else _("Typed in")
        if mode == "auto_check_out":
            return _("By itself")
        if where == "here" and place:
            return _("%s, tablet", place.name) if mode == "kiosk" and not meters else f"{place.name}, {place._in_words(meters)}"
        return dict(self._fields["in_where"]._description_selection(self.env)).get(where, "")

    # ------------------------------------------------------------ hours come from the clock
    def _may_agree(self, employee):
        """Whether this user may validate the hours of this person. Whoever may do that may also type them in."""
        user = self.env.user
        return self.env.su or user.has_group("hr_attendance.group_hr_attendance_user") or employee.sudo().attendance_manager_id == user

    def _only_the_clock(self, employee):
        """Whether this user may not type in hours for this person. With Odoo's right "Self Attendance Edit", which every new user has,
        people can write down their own hours. Where the clock checks who is at work, that would be a way around it."""
        company = employee.sudo().company_id
        return bool(company.clock_at_work and company.clock_place_ids and not employee.sudo().clock_anywhere and not self._may_agree(employee))

    def _check_typed(self, employee, vals):
        """What is still up to everybody: messages, and their break if the company wants that (Odoo's "Break Management"). All the rest is
        refused, whatever it is. What looks calculated isn't safe either: Odoo lets people write "worked_hours" as well."""
        messages = self.env["mail.thread"]._fields.keys() | self.env["mail.activity.mixin"]._fields.keys()
        breaks = {"break_duration"} if employee.sudo().company_id.attendance_break_management else set()
        if vals.keys() - messages - breaks and self._only_the_clock(employee):
            raise UserError(_("These hours come from the clock. If you forgot it, open the clock at the top of the screen and tap "
                              "“Forgot the clock?”. A manager agrees, then it counts."))
        if any(vals[name] and not (name.endswith("_mode") and vals[name] == "manual") for name in FROM_THE_CLOCK & vals.keys()) and not self._may_agree(employee):
            raise UserError(_("Only the clock itself says how and where somebody clocked in."))

    @api.model_create_multi
    def create(self, vals_list):
        hours = super().create(vals_list)
        for one in hours.sudo():  # afterwards, because who it is about, and what Odoo fills in, doesn't have to be among the values
            self._check_typed(one.employee_id, {name: one[name] for name in FROM_THE_CLOCK})
        return hours

    def write(self, vals):
        for employee in self.sudo().employee_id | self.env["hr.employee"].browse(vals.get("employee_id") or []):
            self._check_typed(employee, vals)
        return super().write(vals)

    @api.depends("is_manager", "is_own")
    def _compute_can_edit(self):
        super()._compute_can_edit()
        for hours in self.filtered("can_edit"):
            if self._only_the_clock(hours.employee_id):
                hours.can_edit = hours.employee_id.sudo().company_id.attendance_break_management  # their break is still theirs to write down

    def action_validate(self):
        waiting = self.sudo().filtered(lambda hours: hours.said and hours.check_out and hours.state != "validated")
        result = super().action_validate()
        waiting._tell_answer(_("%(who)s agreed: %(when)s counts."))
        return result

    def action_refuse(self):
        """Refuse a long day, and all of it is refused. The first builds of Odoo 20 forget the overtime they cut off: it would still count."""
        waiting = self.sudo().filtered(lambda hours: hours.said and hours.check_out and hours.state != "refused")
        result = super(HrAttendance, self | self._cut_off()).action_refuse()
        waiting._tell_answer(_("%(who)s didn't agree to %(when)s. Talk to each other, or say once more when you came and left."))
        return result

    # ------------------------------------------------------------ forgot the clock
    @api.model
    def clock_say(self, came, left=False, note=""):
        """From the page: when I really came or left."""
        me = self.env.user.employee_id
        if not me:
            raise UserError(_("Your login isn't linked to an employee. Please ask a manager."))
        me._clock_say(came, left, note)
        return True

    def _said_when(self, tz=None):
        """"Tue, Dec 29, 9:00 AM – 5:15 PM", with the overtime that Odoo cut off."""
        tz, left = tz or self.employee_id._clock_tz(), max((self | self._cut_off()).mapped("check_out"))
        day = fields.Datetime.context_timestamp(self.with_context(tz=tz), self.check_in)
        came, left = (clock_time(self.env, moment, tz) for moment in (self.check_in, left))
        return f"{format_date(self.env, day, date_format='EEE, MMM d')}, {came} – {left}"

    def _tell_answer(self, text):
        """A manager answered what somebody said. Whoever has a login gets it as a message, and the others read it at the tablet, the next
        time they clock in or out there. Nobody hears from themselves."""
        for hours in self:
            hours.write({"said_by_id": self.env.uid, "said_told": False})
            them = hours.employee_id.user_id.filtered("active")
            if them and them != self.env.user:
                words = text % {"who": self.env.user.name, "when": hours._said_when()}
                hours.message_post(body=words, author_id=self.env.user.partner_id.id, partner_ids=them.partner_id.ids, subtype_xmlid="mail.mt_comment")

    def _tell_manager(self):
        me = self.employee_id
        tz = me._clock_tz()

        def when(moment):
            day = fields.Datetime.context_timestamp(self.with_context(tz=tz), moment)
            return f"{format_date(self.env, day, date_format='EEE, MMM d')}, {clock_time(self.env, moment, tz)}"

        body = _("%(name)s forgot the clock and says: came %(came)s, left %(left)s. “%(note)s” If that's right, press Validate.",
                 name=me.name, came=when(self.check_in), left=when(self.check_out) if self.check_out else _("not yet"), note=self.said_note or "-")
        self.message_post(body=body, author_id=me.work_contact_id.id or None, partner_ids=me._who_agrees().partner_id.ids, subtype_xmlid="mail.mt_comment")

    def _update_tolerance_state(self):
        """Odoo can validate what is close to the plan by itself. What somebody said waits for a manager."""
        return super(HrAttendance, self.filtered(lambda hours: not hours.said))._update_tolerance_state()
