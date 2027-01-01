"""Who is here right now. The page has no data of its own: it looks at the clock, at the plan and at approved time off.

Who may see what is decided here, and nowhere else:
  - whoever manages all attendances sees everybody, with times
  - an approver sees the times of their own people
  - everybody else sees who is here, if the company wants that. Not since when, and not who is late
  - the screen on the wall is like everybody else, and only knows names"""
from collections import Counter
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

from .plan import DAY, minus

TOUCH = timedelta(seconds=5)
LONG = timedelta(hours=14)  # a clock that runs longer was most likely forgotten
GONE = timedelta(hours=4)  # away for longer: went home, and whoever comes back after that comes for something new
OTHERS = {"late": "expected", "long": "gone", "missed": None}  # what everybody else sees instead. None: nothing


class HereToday(models.AbstractModel):
    _inherit = "here.today"

    # ------------------------------------------------------------ who may look
    def _is_boss(self):
        return self.env.user.has_group("hr_attendance.group_hr_attendance_user")

    def _may_look(self, companies=None):
        """In the chosen company, or in one of these."""
        user = self.env.user
        return user._is_internal() and (any((companies or self.env.company).sudo().mapped("here_everybody")) or user.has_group("hr_attendance.group_hr_attendance_officer"))

    @api.model
    def load(self):
        """The page, for whoever asks."""
        if not self._may_look():
            raise AccessError(_("Only managers see who is here today. An administrator can open this page to everybody in the settings of Attendances."))
        company, user, boss = self.env.company, self.env.user, self._is_boss()
        people = self._people(company)
        full = people if boss else people.filtered(lambda one: user in (one.attendance_manager_id, one.user_id))
        if not company.here_everybody:
            people = full
        rows, public = self._look(company, people)
        return {
            "company": company.name, "now": fields.Datetime.to_string(fields.Datetime.now()), "tz": company._here_zone().key, "boss": boss or bool(full - user.employee_ids),
            "wall": user.has_group("hr_attendance.group_hr_attendance_manager"), "breaks": "clock.breaks" in self.env,
            "people": [self._row(row, people) if row["id"] in full.ids else self._less(row, row["id"] in public)
                       for row in rows if row["id"] in full.ids or OTHERS.get(row["state"], True)],
            "rest": len(people) - len(rows),
        }

    def _row(self, row, people):
        """With all times, and with a number to call for whoever should be here."""
        person = people.browse(row["id"])
        phone = row["state"] in ("late", "missed") and (person.mobile_phone or person.work_phone)
        return {**{key: fields.Datetime.to_string(value) if key in ("since", "again", "start", "left", "back") and value else value for key, value in row.items()}, "phone": phone or "", "full": True}

    def _less(self, row, public=False):
        """For everybody else: that somebody is here, not since when. A plan that everybody can look up in the schedule is no secret."""
        state = OTHERS.get(row["state"], row["state"])
        start = row.get("start") if public and state == "expected" else None
        return {"id": row["id"], "name": row["name"], "state": state, **({"start": fields.Datetime.to_string(start)} if start else {})}

    def _wall(self, company):
        """For the screen on the wall: first names, and where they are. Nothing else. Two with the same name get the first letter of the last one."""
        rows = [row for row in self._look(company, self._people(company))[0] if OTHERS.get(row["state"], True)]
        words = {row["id"]: row["name"].split() or [""] for row in rows}
        often = Counter(name[0].lower() for name in words.values())
        return [{"state": row["state"], "name": " ".join([name[0], f"{name[-1][0]}."] if often[name[0].lower()] > 1 and len(name) > 1 else name[:1])}
                for row in map(self._less, rows) for name in [words[row["id"]]]]

    def _people(self, company):
        return self.env["hr.employee"].sudo().search([("company_id", "=", company.id)], order="name, id")

    # ------------------------------------------------------------ who is where
    def _look(self, company, people):
        """([{"id", "name", "state", ...}] for everybody who is here, was here or should be here today, {whose plan is public})"""
        now, (start, stop) = fields.Datetime.now(), company._here_day()
        clock, off = self._clock(people, start), self._off(company, people, start, stop)
        plans, public = self._plans(company, people, start, stop)
        breaks = people._breaks_now() if "clock.breaks" in self.env else {}
        rows = []
        for person in people:
            number = person.id
            on = breaks.get(number)
            state = (self._on_a_break(on) if on else self._at_work(clock.get(number), now) or
                     self._not_here(clock.get(number), plans.get(number, []), off.get(number, []), now, start, timedelta(minutes=company.here_late), number in public))
            if state:
                rows.append({"id": number, "name": person.name, **state})
        return rows, public

    def _clock(self, people, start):
        """{employee id: when they came, when they went (None: still here), and since when the clock runs}. A break in between is no end."""
        found, gone = {}, GONE
        for part in self.env["hr.attendance"].sudo().search([
                ("employee_id", "in", people.ids), "|", ("check_out", "=", False), ("check_out", ">", start - DAY), ("state", "!=", "refused"),
                ("in_mode", "!=", "technical"), ("work_entry_type_id.count_as", "=", "working_time")], order="check_in"):
            if part.time_rule_id.threshold_operator == "less_than":
                continue  # Odoo writes down itself what is missing
            last = found.get(part.employee_id.id)
            away = part.check_in - last["left"] if last and last["left"] else None
            came = last["came"] if away is not None and away < gone else part.check_in
            runs = last["runs"] if away is not None and away <= TOUCH else part.check_in  # Odoo cuts a long day into parts: nobody was away
            found[part.employee_id.id] = {"came": came, "left": part.check_out or None, "runs": runs}
        return found

    def _on_a_break(self, on):
        back = on["since"] + timedelta(minutes=on["minutes"], seconds=59)  # the next full minute, as the clock says it: nobody reads the seconds
        return {"state": "break", "since": on["since"], "back": back.replace(second=0), "kind": on["kind"]}

    def _at_work(self, clock, now):
        if clock and not clock["left"]:
            again = {"again": clock["runs"]} if clock["runs"] > clock["came"] else {}  # back from a break: that's what the clock itself says
            return {"state": "long" if now - clock["runs"] > LONG else "here", "since": clock["came"], **again}
        return None

    def _not_here(self, clock, plans, off, now, start, patience, scheduled):
        """Not here: still to come, late, didn't come at all, off, or gone. Each shift counts by itself: whoever goes home in the middle of one
        isn't late for the rest of it, and is still expected for the next one."""
        left = clock["left"] if clock else None
        planned = [plan for plan in plans if plan[0] >= start or plan[1] > now]  # what began yesterday, as long as it goes on
        coming = minus(planned, off)
        if left:
            # Whoever worked when nothing was planned, like a night instead of the day, isn't late a few hours later.
            as_planned = any(plan[0] < left and plan[1] > clock["came"] for plan in plans if plan[1] > start or left <= start)
            done = left if as_planned else left + GONE  # nobody waits for them in a shift that began before that
            if left > start or any(plan[0] < min(start, done) for plan in planned):
                coming = [plan for plan in coming if plan[2] and plan[0] >= done]
            else:
                left = None  # yesterday, and the night they left is over: no news any more
        gone = {"left": left} if left else {}
        if coming:
            first, _last, timed = coming[0]
            state = "expected" if not timed or now < first + patience else "late" if now < coming[-1][1] else "missed"
            return {"state": state, "start": first if timed else None, **gone}
        if left:
            return {"state": "gone", **gone}
        # With a schedule, nobody plans whoever is off. With Odoo's working hours, a day off on a free Sunday is no news.
        return {"state": "off"} if any(last > start for _first, last, _days in off) and (planned or scheduled) else None

    # ------------------------------------------------------------ the screen on the wall
    @api.model
    def wall(self, change=""):
        """The end of the address for the screen on the wall: the page puts in front of it how this manager reached Odoo.
        "new" makes a new one, so that the old one is worth nothing, and "off" takes it away."""
        if not self.env.user.has_group("hr_attendance.group_hr_attendance_manager"):
            raise AccessError(_("Only an administrator of Attendances sets up the screen on the wall."))
        company = self.env.company
        if change == "new":
            company._here_new_key()
        elif change == "off":
            company.sudo().here_key = False
        key = company.sudo().here_key
        return f"/here/{key}" if key else ""
