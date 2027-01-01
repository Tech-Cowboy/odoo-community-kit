"""Who should be here today, and who is off."""
from collections import defaultdict
from datetime import UTC, timedelta
from zoneinfo import ZoneInfo

from odoo import models

DAY, WEEK = timedelta(days=1), timedelta(days=7)
TOUCH = timedelta(minutes=1)


def join(plans):
    """Parts that touch are one shift. Odoo's working hours end at midnight, and the second half of a night is a part of its own there."""
    whole = []
    for start, stop, timed in sorted(plans):
        if whole and timed and whole[-1][2] and start - whole[-1][1] <= TOUCH:
            whole[-1] = (whole[-1][0], max(whole[-1][1], stop), True)
        else:
            whole.append((start, stop, timed))
    return whole


def minus(plans, leaves):
    """What is left of a plan when somebody is off for a part of it. Times without a clock ("8 hours on that day") are left as they are.
    Whoever is off for whole days is off for the shifts that begin on them, also for the hours of a night after midnight."""
    for first, last, whole_days in leaves:
        left = []
        for start, stop, timed in plans:
            if last <= start or first >= stop or whole_days and start < first:
                left.append((start, stop, timed))
            elif timed and not whole_days:
                left += [(one, other, True) for one, other in ((start, first), (last, stop)) if one < other]
            elif not timed and (first > start or last < stop):
                left.append((start, stop, timed))
        plans = left
    return sorted(plans)


class HereToday(models.AbstractModel):
    _name = "here.today"
    _description = "Here Today"

    def _plans(self, company, people, start, stop):
        """({employee id: [(from, to, is it a time by the clock?), ...]}, {who has them from the schedule, which everybody can look up})
        Also those of yesterday: whoever left before midnight left one of them.

        From the Week Schedule of this kit for whoever has a shift there, in the week before or the week after. Everybody else keeps the working
        hours that Odoo has for them, because some only plan one team with the schedule."""
        plans, scheduled = defaultdict(list), set()
        if "week.schedule" in self.env:
            shifts, ours = self.env["week.schedule"].with_company(company)._shifts(), ("company_id", "=", company.id)
            scheduled = {person.id for [person] in shifts._read_group([ours, ("start", "<", stop + WEEK), ("stop", ">", start - WEEK)], ["employee_ids"])}
            for shift in shifts.search([ours, ("start", "<", stop + DAY), ("stop", ">", start - DAY)]) if scheduled else []:
                for person in shift.employee_ids:
                    plans[person.id].append((shift.start, shift.stop, True))
        for calendar, group in people.filtered(lambda one: one.id not in scheduled).grouped("resource_calendar_id").items():
            if calendar and not calendar._is_flexible():
                self._plans_from_hours(company, calendar, group, start - DAY, stop + DAY, plans)
        return {person: [plan for plan in join(its) if plan[0] < stop and plan[1] > start - DAY] for person, its in plans.items()}, scheduled

    def _plans_from_hours(self, company, calendar, people, start, stop, plans):
        """Odoo's own working hours, without public holidays. By the clock of each person, unless that is on UTC like in a new Odoo."""
        zones = defaultdict(self.env["resource.resource"].browse)
        for person in people:
            zones[ZoneInfo(person.tz) if person.tz and person.tz != "UTC" else company._here_zone()] |= person.resource_id
        found = calendar._work_intervals_batch(
            start.replace(tzinfo=UTC), stop.replace(tzinfo=UTC), resources_per_tz=dict(zones),
            domain=[("count_as", "=", "absence"), ("resource_id", "=", False), ("company_id", "in", [False, company.id])])
        has_dates = "contract_date_start" in self.env["hr.employee"]._fields
        for person in people:
            # Nobody is expected before their first day or after their last: a day outside the contract is not "late", it is not theirs at all.
            starts = has_dates and person.contract_date_start
            ends = has_dates and person.contract_date_end
            # Working hours can also be "8 hours on that day", without a time. Then nobody can be late.
            parts = join((first, last, not any(line.duration_based for line in lines)) for first, last, lines in found[person.resource_id.id])
            plans[person.id] = [(first.astimezone(UTC).replace(tzinfo=None), last.astimezone(UTC).replace(tzinfo=None), timed) for first, last, timed in parts
                                if (not starts or first.date() >= starts) and (not ends or first.date() <= ends)]

    def _off(self, company, people, start, stop):
        """{employee id: [(from, to, whole days?), ...]}: time off that is approved. Never what for. Also that of yesterday, for the night after it."""
        off = defaultdict(list)
        for leave in self.env["hr.leave"].sudo().search([
                ("employee_id", "in", people.ids), ("state", "=", "validate"), ("work_entry_type_id.count_as", "=", "absence"),
                ("date_from", "<", stop + 2 * DAY), ("date_to", ">", start - 2 * DAY)]):
            first, last, whole_days = leave.date_from, leave.date_to, leave.work_entry_type_request_unit == "day"
            if whole_days:  # from midnight to midnight
                first, last = company._here_day(leave.request_date_from)[0], company._here_day(leave.request_date_to)[1]
            elif leave.employee_id.tz == "UTC":  # as with the working hours: "from 8" was meant by the clock on the wall
                first, last = (moment.replace(tzinfo=company._here_zone()).astimezone(UTC).replace(tzinfo=None) for moment in (first, last))
            if first < stop and last > start - DAY:
                off[leave.employee_id.id].append((first, last, whole_days))
        return off
