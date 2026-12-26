"""How the hours get onto a pay sheet: read the clock, join what belongs together, split off overtime, put time off next to it."""
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from zoneinfo import ZoneInfo

from odoo import _, api, models
from odoo.tools import format_date

from .hours import IMPOSSIBLE, LONG, TOUCHING, Stretch, as_clock, join, meal_breaks, split_week

MUST = ("open", "twice", "impossible")  # nobody can be paid like this
CAN_BE_RIGHT = ("long", "clocked_out")  # until a manager says that it is right
PREMIUMS = ("meal_missed", "meal_late", "second_missed", "second_late")
FULL_DAY = 9 * 60  # hours and time off on one day, together


class PaySheet(models.Model):
    _inherit = "pay.sheet"

    # ------------------------------------------------------------ days, where the business is
    @api.model
    def _today(self):
        return datetime.now(ZoneInfo(self.tz or self._time_zone(self.env.company))).date()

    @api.model
    def _time_zone(self, company):
        """A new Odoo has its company on UTC, which is hardly ever where the business is. Then the last sheet or the user knows better."""
        if company.tz and company.tz != "UTC":
            return company.tz
        return self.tz or self.search([("company_id", "=", company.id), ("tz", "!=", False)], limit=1).tz or self.env.user.tz or "UTC"

    def _midnight(self, day):
        """When a day begins, as the database keeps it."""
        return datetime.combine(day, time(), ZoneInfo(self.tz)).astimezone(UTC).replace(tzinfo=None)

    def _local(self, moment):
        return moment.replace(tzinfo=UTC).astimezone(ZoneInfo(self.tz))

    def _week(self, day):
        """The first day of the workweek that this day is in."""
        return day - timedelta(days=(day.isoweekday() - int(self.week_start)) % 7)

    # ------------------------------------------------------------ keeping it on the sheet
    def _refresh(self):
        """Take the numbers over as they are now. An approved sheet keeps its own."""
        for sheet in self.sudo().filtered(lambda one: one.state == "open"):
            sheet.write({"rule": sheet.company_id.pay_rule, "week_start": sheet.company_id.pay_week_start, "tz": sheet._time_zone(sheet.company_id)})
            people, issues = sheet._work_out()
            old = {line.employee_id.id: line for line in sheet.line_ids}
            for employee, values in people.items():
                if employee in old:
                    old.pop(employee).write(values)
                else:
                    self.env["pay.sheet.line"].sudo().create({**values, "sheet_id": sheet.id, "employee_id": employee})
            for line in old.values():
                line.unlink()
            sheet.issues = issues

    def _numbers(self):
        """{employee: what is on the sheet}, to compare. The database gives back an empty {} as False."""
        return {line.employee_id.id: {"days": line.days or {}, "kinds": line.kinds or {}, "premiums": line.premiums} for line in self.sudo().line_ids}

    def _changes(self):
        """What would be different if this was worked out now: [{"name", "was", "now"}]."""
        was, now = self._numbers(), self.sudo()._work_out()[0]
        worked = lambda values: sum(sum(parts[:3]) for parts in values["days"].values()) if values else 0
        off = lambda values: sum(parts[3] for parts in values["days"].values()) if values else 0
        found = []
        for employee in self.env["hr.employee"].sudo().browse(now.keys() | was.keys()).sorted("name"):
            before, after = was.get(employee.id), now.get(employee.id)
            if before != after:
                other = _("%s time off") if off(before) != off(after) else "%s"
                measure = off if off(before) != off(after) else worked
                found.append({"name": employee.name, "was": other % as_clock(measure(before)), "now": other % as_clock(measure(after))})
        return found

    # ------------------------------------------------------------ working it out
    def _work_out(self):
        """What belongs on this sheet right now: ({employee: {"days", "kinds", "premiums"}}, [what to look at])."""
        self.ensure_one()
        people, issues = {}, []
        line = lambda employee: people.setdefault(employee.id, {"days": {}, "kinds": {}, "premiums": 0})
        parts = lambda employee, day: line(employee)["days"].setdefault(str(day), [0, 0, 0, 0])
        within = lambda day: self.first <= day <= self.last

        for employee, stretches in self._stretches().items():
            days = {}
            for one in stretches:  # a shift past midnight counts for the day it began on
                days.setdefault(self._local(one.start).date(), []).append(one)
            minutes = {day: round(sum(one.worked for one in some)) for day, some in days.items()}
            # Overtime is counted by the week, so the weeks at both ends are split as a whole, and only the days of this sheet are kept.
            for first in {self._week(day) for day in days}:
                for day, split in split_week({day: minutes[day] for day in days if self._week(day) == first}, self.rule).items():
                    if within(day):
                        parts(employee, day)[:3] = split
            for day in sorted(filter(within, days)):
                found = self._look_at(days[day])
                line(employee)["premiums"] += any(kind in PREMIUMS for kind, _one in found)  # one a day at most
                issues += [{"employee": employee.id, "day": str(day), "kind": kind, "minutes": round(one.length) if one else 0,
                            "ids": list(one.ids) if one else [], "seen": one.seen if one else ""} for kind, one in found]

        for leave in self._time_off():
            employee, per_day = leave.employee_id, {day: minutes for day, minutes in self._per_day(leave).items() if within(day) and minutes}
            if leave.state != "validate":
                issues += [{"employee": employee.id, "day": str(max(leave.request_date_from, self.first)), "kind": "leave_waits", "minutes": 0, "ids": []}]
                continue
            for day, minutes in per_day.items():
                parts(employee, day)[3] += minutes
                kind = leave.work_entry_type_id.name
                line(employee)["kinds"][kind] = line(employee)["kinds"].get(kind, 0) + minutes
        issues += [{"employee": employee, "day": day, "kind": "both", "minutes": sum(some[:3]), "ids": []}
                   for employee, values in people.items() for day, some in values["days"].items() if some[3] and sum(some[:3]) and sum(some) > FULL_DAY]
        issues += self._other_midnight() + self._other_company(people)
        return people, sorted(issues, key=lambda issue: (issue["kind"] not in MUST, issue["kind"] not in CAN_BE_RIGHT, issue["day"], issue["employee"]))

    def _stretches(self, employee=None):
        """{employee: [from coming to going]} for the weeks that this sheet touches."""
        return self._began(self._midnight(self._week(self.first)), self._midnight(self._week(self.last) + timedelta(days=7)), employee)

    def _began(self, start, stop, employee=None):
        """The same for whatever began between these two moments."""
        one = timedelta(days=1)  # more at both ends, because Odoo may have cut a night in two at midnight
        rows = self.env["hr.attendance"].sudo().with_context(active_test=False).search([
            ("employee_id", "=", employee.id) if employee else ("employee_id.company_id", "=", self.company_id.id),
            # Not: what Odoo enters for days without a clock-in, what was refused, and missing hours that a rule wrote down.
            ("in_mode", "!=", "technical"), ("state", "!=", "refused"), ("work_entry_type_id.count_as", "=", "working_time"),
            ("check_in", ">=", start - one), ("check_in", "<", stop + one)], order="check_in, id")
        found = {}
        for person, some in rows.grouped("employee_id").items():
            stretches = join(Stretch(row.check_in, row.check_out or None, row.break_duration * 60, (row.id,)) for row in some)
            found[person] = [stretch for stretch in stretches if start <= stretch.start < stop]
        return found

    def _other_midnight(self):
        """The approved sheet right before or after this one counts its days in another time zone, because the company's was changed since. Then
        one day ends at another moment than the next one begins, and what began in between is on neither of the two sheets, or on both."""
        one, found = timedelta(days=1), []
        for other in self.search([("company_id", "=", self.company_id.id), ("state", "=", "approved"), ("tz", "!=", self.tz),
                                  "|", ("last", "=", self.first - one), ("first", "=", self.last + one)]):
            before = other.last < self.first
            ours, theirs = (sheet._midnight(self.first if before else other.first) for sheet in (self, other))
            for employee, stretches in self._began(min(ours, theirs), max(ours, theirs)).items():
                if minutes := round(sum(one.worked for one in stretches)):
                    found.append({"employee": employee.id, "day": str(self.first if before else self.last), "minutes": minutes, "ids": [],
                                  "kind": "on_neither" if (ours > theirs) == before else "on_both"})
        return found

    def _other_company(self, people):
        """Somebody who changed to this company after another one had approved their hours is on both sheets with them."""
        found = []
        for line in self.env["pay.sheet.line"].sudo().search([
                ("employee_id", "in", list(people)), ("sheet_id.company_id", "!=", self.company_id.id), ("sheet_id.state", "=", "approved"),
                ("sheet_id.first", "<=", self.last), ("sheet_id.last", ">=", self.first)]):
            days = people[line.employee_id.id]["days"]
            both = {day: sum(some) for day, some in days.items() if sum(some) and sum((line.days or {}).get(day, []))}
            if both:
                found.append({"employee": line.employee_id.id, "day": min(both), "kind": "other_company", "minutes": sum(both.values()), "ids": []})
        return found

    def _look_at(self, stretches):
        """What a manager should know about one day of one person: [(kind, which stretch)]."""
        found = []
        for one in stretches:
            rows = self.env["hr.attendance"].sudo().browse(one.ids)
            checked = one.seen in rows.mapped("pay_checked")
            if not one.stop:
                found.append(("open", one))
            elif one.length > IMPOSSIBLE:
                found.append(("impossible", one))
            elif one.length > LONG and not checked:
                found.append(("long", one))
            elif "auto_check_out" in rows.mapped("out_mode") and not checked:
                found.append(("clocked_out", one))
            if "draft" in rows.mapped("state"):
                found.append(("hours_wait", one))
        found += [("twice", after) for one, after in pairwise(stretches) if one.stop and after.start < one.stop - TOUCHING]
        if self.rule == "california":
            found += [(kind, None) for kind in meal_breaks([one for one in stretches if one.stop])]
        return found

    def _time_off(self):
        """Time off on these days: approved, or still waiting for it. Kinds that count as work, such as working from home, are not time off."""
        return self.env["hr.leave"].sudo().with_context(active_test=False).search([
            ("employee_id.company_id", "=", self.company_id.id), ("state", "in", ("validate", "confirm", "validate1")),
            ("work_entry_type_id.count_as", "=", "absence"), ("request_date_from", "<=", self.last), ("request_date_to", ">=", self.first)],
            order="request_date_from, id")

    def _per_day(self, leave):
        """{day: minutes} of one request, spread the way the person's working schedule has these days."""
        employee, others = leave.employee_id, [("count_as", "=", "absence"), ("holiday_id", "!=", leave.id)]
        planned = employee.with_context(compute_leaves=not leave.work_entry_type_id.include_public_holidays_in_duration)._list_work_time_per_day(
            leave.date_from, leave.date_to, calendar=leave.resource_calendar_id, domain=others)[employee.id]
        if not planned:  # nothing on the schedule then: the same for every day
            planned = [(leave.request_date_from + timedelta(days=number), 1)
                       for number in range((leave.request_date_to - leave.request_date_from).days + 1)]
        total = sum(hours for _day, hours in planned)
        return {day: round(leave.number_of_hours * 60 * hours / total) for day, hours in planned}

    # ------------------------------------------------------------ in words
    def _issues_in_words(self):
        """The same as `issues`, with names and sentences in the language of whoever is looking."""
        # Somebody who is only here because of a question, such as time off that waits, can be deleted. Nobody can who has hours on a pay sheet.
        names = {one.id: one.name for one in self.env["hr.employee"].sudo().browse({issue["employee"] for issue in self.issues or []}).exists()}
        words = {
            "open": _("no clock-out"), "twice": _("the same time is there twice"), "impossible": _("%s in one go"),
            "long": _("%s in one go. Forgot to clock out?"), "clocked_out": _("clocked out by Odoo, not by the person"),
            "hours_wait": _("not approved in Attendances yet"), "leave_waits": _("time off is not approved yet"), "both": _("worked %s on a day with time off"),
            "meal_missed": _("no meal break"), "meal_late": _("meal break after more than 5 hours"), "second_missed": _("no second meal break"),
            "second_late": _("second meal break after more than 10 hours"),
            "meal_agreed": _("no meal break, 6 hours or less. Fine if you both agreed"),
            "second_agreed": _("no second meal break, 12 hours or less. Fine if you both agreed"),
            "on_neither": _("%s around midnight are on no pay sheet, because the time zone was changed"),
            "on_both": _("%s are on the pay sheet next to this one too, because the time zone was changed"),
            "other_company": _("%s are on another company's pay sheet too, from this day on"),
        }
        found = []
        for issue in self.issues or []:
            text = words[issue["kind"]]
            found.append({
                **issue, "name": names.get(issue["employee"]) or _("Somebody who was deleted"), "date": issue["day"],
                "day": format_date(self.env, date.fromisoformat(issue["day"]), date_format="EEE, MMM d"),
                "text": text % as_clock(issue["minutes"]) if "%s" in text else text,
                "must": issue["kind"] in MUST, "settle": issue["kind"] in CAN_BE_RIGHT})
        return found
