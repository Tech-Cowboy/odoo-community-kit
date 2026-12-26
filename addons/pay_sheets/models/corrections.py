"""One day of one person, and putting it right. This uses the rights of whoever does it, and Odoo keeps track of the change in Attendances."""
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo import _, models
from odoo.exceptions import UserError
from odoo.tools import format_date

from .hours import Stretch


class PaySheet(models.Model):
    _inherit = "pay.sheet"

    # ------------------------------------------------------------ numbers from the browser, where anybody can write anything
    def _whose(self, employee_id, day=None):
        """The person and the day, if they have anything to do with this sheet: somebody of its company, or on it, and one of its days."""
        employee, when = self.env["hr.employee"].sudo().browse(employee_id).exists(), day and date.fromisoformat(day)
        if not employee or employee.company_id != self.company_id and employee not in self.sudo().line_ids.employee_id:
            raise UserError(_("This person is not in the company of this pay sheet, or was deleted."))
        if when and not self.first <= when <= self.last:
            raise UserError(_("This day is not on this pay sheet."))
        return employee, when

    def _rows(self, ids, employee=None):
        """The attendances with these numbers, if they are this person's, or at least of somebody who has to do with this sheet."""
        rows = self.env["hr.attendance"].browse(ids).exists()
        for person in rows.sudo().employee_id:
            if self._whose(person.id)[0] != (employee or person):
                raise UserError(_("These hours are somebody else's."))
        return rows

    # ------------------------------------------------------------ one day of one person

    def day(self, employee_id, day):
        """What happened on this day, for the small window behind a number."""
        self.ensure_one()
        self.check_access("read")
        employee, when = self._whose(employee_id, day)
        stretches = [one for one in self.sudo()._stretches(employee).get(employee, []) if self._local(one.start).date() == when]
        clock = lambda moment: self._local(moment).strftime("%H:%M") if moment else ""
        points = [issue for issue in self._issues_in_words() if issue["employee"] == employee_id and issue["date"] == day]
        off = [{"name": leave.work_entry_type_id.name, "minutes": minutes, "waits": leave.state != "validate"}
               for leave in self.sudo()._time_off().filtered(lambda one: one.employee_id == employee) if (minutes := self.sudo()._per_day(leave).get(when))]
        return {"name": employee.name, "day": format_date(self.env, when, date_format="EEEE, MMM d"), "off": off,
                "points": [issue["text"] for issue in points if not issue["ids"]],
                "stretches": [{"ids": one.ids, "seen": one.seen, "start": clock(one.start), "stop": clock(one.stop), "pause": round(one.pause),
                               "came": one.start.isoformat(), "went": one.stop and one.stop.isoformat(), "minutes": round(one.worked),
                               "next_day": bool(one.stop) and self._local(one.stop).date() > when,
                               "points": [issue for issue in points if issue["ids"] == list(one.ids)]} for one in stretches]}

    def save_day(self, employee_id, day, stretches):
        """New times for one day, as [{"ids", "start": "08:00", "stop": "17:00", "pause": minutes, "gone": true to remove it}]. All of it, or nothing."""
        self.ensure_one()
        self.check_access("write")
        self._check_open()
        employee, when = self._whose(employee_id, day)
        rows = [self._rows(one["ids"], employee) for one in stretches]
        for one, some in zip(stretches, rows):
            if one["gone"]:
                some.exists().unlink()
        for one, some in zip(stretches, rows):
            if not one["gone"]:
                self._save_stretch(employee, when, some.exists(), one["start"], one["stop"], one["pause"])
        self._refresh()

    def _save_stretch(self, employee, day, rows, start, stop, pause):
        """Odoo may have cut this stretch into several attendances: the first one gets the times and the others go. Then Odoo cuts it anew,
        if its own rules say so."""
        if not start or not stop:
            raise UserError(_("Say when they came and when they left."))
        begin, end = (datetime.combine(day, time.fromisoformat(clock)) for clock in (start, stop))
        if end <= begin:
            end += timedelta(days=1)  # past midnight
        first, last = rows.sorted("check_in")[:1], rows.sorted("check_in")[-1:]
        came, left = self._moment(begin, first.check_in), self._moment(end, last.check_out)
        values = {"check_in": came, "check_out": left, "break_duration": max(pause, 0) / 60, "pay_checked": Stretch(came, left, max(pause, 0)).seen}
        (rows - first).unlink()
        if first:
            first.write(values)
        else:
            first.create({**values, "employee_id": employee.id})

    def _moment(self, clock, was):
        """What the clock on the wall shows, as the database keeps it. What still reads the same as before was not touched, so it stays what it
        was, with its seconds. That matters most when the clocks go back: then the same hour comes twice, and typed anew it is the first one."""
        if was and self._local(was).replace(tzinfo=None, second=0, microsecond=0) == clock:
            return was
        return clock.replace(tzinfo=ZoneInfo(self.tz)).astimezone(UTC).replace(tzinfo=None)

    def settle(self, ids, seen):
        """It looks unusual, and it is right. That goes for the times that were on the screen, and not for what somebody changes afterwards."""
        self.check_access("write")
        self._check_open()
        self._rows(ids).write({"pay_checked": seen})
        self._refresh()
