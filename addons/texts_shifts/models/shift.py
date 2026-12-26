"""Tell people about their shifts. A shift remembers what each person was told. Two minutes after a change we compare, and text only
what is really news. So dragging a shift back and forth costs one text, or none.

What the usual week does by itself (see week_schedule, it says so with from_usual) is no news: everybody knows their usual week, and one change
of it would be a text for each of the coming weeks. What a manager changes in a single one of these shifts is."""
from datetime import timedelta

from odoo import api, fields, models

WAIT = timedelta(minutes=2)


class StaffShift(models.Model):
    _inherit = "staff.shift"

    told = fields.Json(copy=False, groups="hr.group_hr_user")  # {employee: [role, start, end]}

    @api.model_create_multi
    def create(self, vals_list):
        shifts = super().create(vals_list)
        shifts.filtered("employee_ids")._text_later()
        return shifts

    def write(self, vals):
        result = super().write(vals)
        if {"name", "start", "stop", "employee_ids"} & set(vals):
            self._text_later()
        return result

    def unlink(self):
        for shift in self.sudo() if not self.env.context.get("from_usual") else ():
            shift._text_people({}, shift.told or {})
        return super().unlink()

    # Nobody needs a text about what they just did themselves
    def action_take(self):
        super().action_take()
        me = str(self.env.user.sudo().employee_id.id)
        self.sudo().told = {**(self.sudo().told or {}), me: self.sudo()._now()[me]}

    def action_drop(self):
        super().action_drop()
        me = str(self.env.user.sudo().employee_id.id)
        self.sudo().told = {person: what for person, what in (self.sudo().told or {}).items() if person != me}

    def _text_later(self):
        if self.env.context.get("from_usual"):
            for shift in self.sudo():  # later changes are compared with this. It is only a note, so nobody else's write has to hear of it
                super(StaffShift, shift).write({"told": shift._now()})
            return
        at = fields.Datetime.now() + WAIT
        for shift in self:
            self.env["staff.bridge.job"].sudo().create({"direction": "out", "kind": "shift_text", "number": shift.id, "contact": 0, "next_try": at})
        self.env.ref("staff_bridge.cron_queue").sudo()._trigger(at)

    def _now(self):
        return {str(person.id): [self.name, str(self.start), str(self.stop)] for person in self.employee_ids}

    @api.model
    def _text_changes(self, number):
        shift = self.browse(number).exists()
        if not shift:
            return "Deleted in the meantime"
        now = shift._now()
        count = shift._text_people(now, shift.told or {})
        shift.told = now
        return f"{shift.display_name}. " + (f"{count} told" if count else "Nothing new")

    def _text_people(self, now, told):
        """How many were told something."""
        count = 0
        for person in now.keys() | told.keys():
            new, old = now.get(person), told.get(person)
            employee = self.env["hr.employee"].sudo().browse(int(person)).exists()
            start = fields.Datetime.to_datetime((new or old)[1])
            if new == old or not employee.active or start <= fields.Datetime.now():  # nor does whoever has left the company
                continue
            words = "You have a shift: " if not old else "Your shift has changed. It is now: " if new else "This shift is no longer yours: "
            self.env["staff.text"]._tell(employee, words + self._text_when(new or old), start=start)
            count += 1
        return count

    @api.model
    def _text_when(self, what):
        """Greenhouse, Tue, Dec 29, 8:00 AM to 4:00 PM"""
        texts, (start, stop) = self.env["staff.text"], map(fields.Datetime.to_datetime, what[1:])
        return f"{what[0]}, {texts._clock(start)} to {texts._clock(stop).rpartition(', ')[2]}"
