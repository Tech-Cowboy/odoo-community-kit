"""What waits about the people: time off, clocks that still run, and shifts without anybody."""
from datetime import timedelta

from odoo import _, fields, models
from odoo.exceptions import UserError

AHEAD = 14  # days that a shift without anybody shows up before it starts
YES = ("first_approver_id", "second_approver_id")  # where Odoo writes down who approved time off
RULED = ("state", "work_entry_type_id", "time_rule_id")  # what Odoo's rules for overtime change when somebody is clocked out


class TimeOff(models.AbstractModel):
    _name = "manager.part.time_off"
    _inherit = "manager.part"
    _description = "Time off to approve"
    _waits_in, _urgent, _icon, _first = "hr.leave", 10, "event_available", "request_date_from, id"

    def _title(self):
        return _("Time off to approve")

    def _may(self):
        return super()._may() and self.env.user.has_group("hr_holidays.group_hr_holidays_responsible")

    def _waiting(self):
        """The same ones as with Odoo's own filter "Waiting For Me"."""
        me = self.env.uid
        if self.env.user.has_group("hr_holidays.group_hr_holidays_user"):
            return [("state", "in", ("confirm", "validate1")), "|", ("employee_id.user_id", "!=", me), "|", ("state", "=", "validate1"),
                    ("work_entry_type_id.leave_validation_type", "=", "hr")]
        return [("state", "=", "confirm"), ("employee_id.leave_manager_id", "=", me), ("work_entry_type_id.leave_validation_type", "in", ("manager", "both"))]

    def _rows(self, leaves):
        """Who is away at the same time, and who has shifts on those days: one question for all the rows."""
        first, last = min(leaves.mapped("request_date_from")), max(leaves.mapped("request_date_to"))
        others = self.env["hr.leave.report.calendar"].search([
            ("state", "=", "validate"), ("request_date_from", "<=", last), ("request_date_to", ">=", first)])
        shift_model = self._shift_model()
        shifts = self.env[shift_model].search([
            ("employee_ids", "in", leaves.employee_id.ids), ("start", ">=", self._moment(first)), ("start", "<", self._moment(last + timedelta(days=1)))]
        ) if shift_model and self._has(shift_model, "write") else ()
        rows = []
        for leave in leaves:
            who, start, end = leave.employee_id, leave.request_date_from, leave.request_date_to
            off = others.filtered(lambda one: one.employee_id != who and one.request_date_from <= end and one.request_date_to >= start)
            planned = [shift for shift in shifts if who in shift.employee_ids and start <= self._day_of(shift.start) <= end]
            names = off.employee_id.mapped("name")
            chips = [_("%s is off too", name) for name in names[:2]] + ([_("and %s more", len(names) - 2)] if len(names) > 2 else [])
            if planned:
                chips.append(_("Has a shift then") if len(planned) == 1 else _("Has %s shifts then", len(planned)))
            rows.append({**self._row(leave), "chips": chips})
        return rows

    def _row(self, leave):
        first, last = self._day(leave.request_date_from), self._day(leave.request_date_to)
        days = first if first == last else _("%(first)s to %(last)s", first=first, last=last)
        return {
            "title": leave.employee_id.name, "face": self._face(leave.employee_id),
            "text": _("%(type)s, %(long)s: %(days)s", type=leave.work_entry_type_id.name, long=self._long(leave), days=days),
            "quote": leave.name if leave.name and leave.name.strip("*") else "",  # Odoo shows only stars to whoever may not read the reason
            "late": _("Has started already") if leave.request_date_from <= self._today() else ""}

    def _buttons(self, leave):
        if not (leave.can_validate or leave.can_approve):
            return []
        decline = {"name": "decline", "label": _("Decline"), "ask": "why", "head": _("Decline the time off?"),
                   "help": _("%s gets a message with your words.", leave.employee_id.name)}
        return [{"name": "approve", "label": _("Approve"), "many": _("Time off approved: %(count)s.")}, *([decline] if leave.can_refuse else [])]

    def _do_approve(self, leave, given):
        """No Undo for the second of two answers: Odoo would take back the first one as well, and that was somebody else's."""
        second, before = leave.state == "validate1", {name: leave[name].id for name in YES}
        leave.action_approve()
        if leave.state == "validate1":
            say = _("Your yes is in. Somebody from HR has to approve it as well.")
        else:
            say = _("Approved. %s got a message.", leave.employee_id.name) if leave.employee_id.user_id else _("%s has the time off.", leave.employee_id.name)
        return (say, before) if leave.can_back_to_approve and not second else say

    def _half(self, leave):
        return _("Your yes is in for %(count)s. Somebody from HR has to approve them as well.") if leave.state == "validate1" else ""

    def _undo_approve(self, leave, before):
        """Odoo has told them "accepted" already. So they hear about this as well, before they book anything."""
        if not leave.can_back_to_approve:
            raise UserError(_("Only somebody from HR can take that back."))
        leave.action_back_to_approval()
        leave.write({name: before[name] for name in YES})  # Odoo leaves the name of whoever said yes on it
        if not leave.employee_id.user_id:
            return None
        self._tell(leave, _("This isn't approved yet after all. Please wait for a new answer before you plan with it."))
        return _("It waits again, and %s got a message about it.", leave.employee_id.name)

    def _do_decline(self, leave, why):
        """No Undo: the message is out."""
        leave.action_refuse()
        if why:
            self._tell(leave, why)
        return _("Declined. %s got a message.", leave.employee_id.name) if leave.employee_id.user_id else _("Declined.")

    def _tell(self, leave, words):
        if leave.employee_id.user_id:
            leave.message_post(body=words, partner_ids=leave.employee_id.user_id.partner_id.ids, subtype_xmlid="mail.mt_comment")

    def _long(self, leave):
        """How long, in Odoo's words. Only for a single day, some builds of Odoo say "1 days"."""
        return _("1 day") if leave.number_of_days == 1 and leave.work_entry_type_request_unit != "hour" else leave.duration_display


class Clocks(models.AbstractModel):
    _name = "manager.part.clocks"
    _inherit = "manager.part"
    _description = "Still clocked in since yesterday"
    _waits_in, _urgent, _icon, _first = "hr.attendance", 5, "schedule", "check_in, id"

    def _title(self):
        return _("Still clocked in since yesterday")

    def _may(self):
        return super()._may() and self.env.user.has_group("hr_attendance.group_hr_attendance_officer")

    def _waiting(self):
        return [("check_out", "=", False), ("check_in", "<", self._forgotten_before())]

    def _row(self, clock):
        return {"title": clock.employee_id.name, "face": self._face(clock.employee_id),
                "text": _("Clocked in %(day)s at %(time)s, and never out", day=self._day(clock.check_in), time=self._time(clock.check_in))}

    def _buttons(self, clock):
        end, why = self._likely_end(clock)
        return [{"name": "out", "label": _("Clock out at ..."), "send": _("Clock out"), "ask": "when", "help": why,
                 "head": _("When did %s go home?", clock.employee_id.name), "value": self._wall(end),
                 "from": self._wall(clock.check_in + timedelta(minutes=1)), "to": self._wall(fields.Datetime.now())}]

    def _wall(self, moment):
        return self._local(moment).isoformat()[:16]

    def _likely_end(self, clock):
        """The end of the shift that they had on that day. Without one: after the usual hours of a day."""
        now = fields.Datetime.now()
        shift_model = self._shift_model()
        if shift_model and self._has(shift_model, "write"):
            shift = self.env[shift_model].search([
                ("employee_ids", "in", clock.employee_id.ids), ("start", "<", clock.check_in + timedelta(hours=12)),
                ("stop", ">", clock.check_in), ("stop", "<", now)], order="stop desc", limit=1)
            if shift:
                return shift.stop, _("The shift was planned until %s.", self._time(shift.stop))
        hours = clock.employee_id.resource_calendar_id.hours_per_day or 8
        return min(clock.check_in + timedelta(hours=hours), now), _("Filled in: the usual hours of a day. Please ask if you aren't sure.")

    def _with_it(self, clock):
        return clock.overtime_attendance_ids

    def _do_out(self, clock, moment):
        """With rules for overtime, Odoo divides such a day at once: what is over the planned hours becomes an attendance of its own."""
        before = {field: clock[field].id if field.endswith("_id") else clock[field] for field in RULED}
        had = clock.overtime_attendance_ids
        clock.check_out = moment
        say = _("%(who)s is clocked out: %(day)s at %(time)s.", who=clock.employee_id.name, day=self._day(moment), time=self._time(moment))
        return say, {"was": before, "new": (clock.overtime_attendance_ids - had).ids}

    def _undo_out(self, clock, before):
        """The overtime goes as well. Otherwise it would be in the way when they are clocked out at the right time."""
        clock.overtime_attendance_ids.filtered(lambda one: one.id in before["new"]).unlink()
        clock.check_out = False
        clock.with_context(skip_time_rules=True).write({field: before["was"][field] for field in RULED})

    def _now(self, clock):
        return _("clocked out %(day)s at %(time)s", day=self._day(clock.check_out), time=self._time(clock.check_out)) if clock.check_out else ""


class Shifts(models.AbstractModel):
    _name = "manager.part.shifts"
    _inherit = "manager.part"
    _description = "Shifts without anybody"
    _urgent, _icon, _first = 20, "person_add", "start, id"

    @property
    def _waits_in(self):
        """Not week.shift by name: the model the week schedule actually keeps shifts in, so a bridge that renames it still works."""
        return self._shift_model() or "week.shift"

    def _title(self):
        return _("Shifts that need somebody")

    def _waiting(self):
        now = fields.Datetime.now()
        return [("open_spots", ">", 0), ("start", ">", now), ("start", "<", now + timedelta(days=AHEAD))]

    def _row(self, shift):
        day, names, chips = self._day_of(shift.start), ", ".join(shift.employee_ids.mapped("name")), []
        if shift.needed > 1:
            chips.append(_("%(missing)s of %(needed)s are missing", missing=shift.open_spots, needed=shift.needed))
        if names:
            chips.append(_("With %s", names))
        if shift.is_open:
            chips.append(_("Staff can sign up"))
        start, stop = self._time(shift.start), self._time(shift.stop)
        return {"title": shift.name, "day": str(day), "quote": shift.note or "", "chips": chips,
                "text": _("%(day)s, %(start)s to %(stop)s", day=self._first_up(self._day(day)), start=start, stop=stop),
                "late": _("Starts soon") if day <= self._today() + timedelta(days=1) else ""}

    def _buttons(self, shift):
        return [{"name": "put", "label": _("Put somebody on it"), "ask": "who", "head": _("Who does it?"),
                 "help": _("%(what)s, %(day)s", what=shift.name, day=self._row(shift)["text"])}]

    def _people(self, shift):
        """The schedule knows who is free then. Somebody who isn't can still do it, if the manager knows better: the window asks once more.

        With several companies open, it also names the people of the others, and moves the shift to the company of whoever gets it. Here a
        shift stays where it is."""
        people, rows = [], self.env["week.schedule"].people(shift.start, shift.stop, shift.id)
        team = self.env["hr.employee"].browse([row["id"] for row in rows])
        if "company_id" in shift._fields:  # with the Staff Bridge, all shifts are of one company
            team = team.filtered(lambda one: one.company_id == shift.company_id)
        for row in rows:
            if not row["on"] and row["id"] in team.ids:
                about = self._join(row["job"], row["hours"] and (_("1 hour that week") if row["hours"] == 1 else _("%s hours that week", f"{row['hours']:g}")))
                people.append({"id": row["id"], "name": row["name"], "face": f"/web/image/hr.employee.public/{row['id']}/avatar_128",
                               "off": bool(row["why"]), "sure": bool(row["why"]), "text": self._first_up(row["why"]) or about})
        return people

    def _do_put(self, shift, person):
        """What the schedule would warn about when somebody plans this there, it says here as well."""
        on, person, schedule = shift.employee_ids, self.env["hr.employee"].browse(person), self.env["week.schedule"]
        careful = schedule.check(person.id, shift.start, shift.stop, shift.id)
        schedule.put(shift.id, (on | person).ids, on.ids)
        say = _("%(who)s does it: %(what)s, %(day)s.", who=person.name, what=shift.name, day=self._day(shift.start))
        return _("%(done)s Please check: %(why)s", done=say, why=" ".join(careful)) if careful else say, person.id

    def _undo_put(self, shift, person):
        on = shift.employee_ids
        self.env["week.schedule"].put(shift.id, [one for one in on.ids if one != person], on.ids)

    def _now(self, shift):
        return _("%s does it", ", ".join(shift.employee_ids.mapped("name"))) if shift.employee_ids else ""
