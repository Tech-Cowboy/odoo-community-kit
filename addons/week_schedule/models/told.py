"""Who knows what. A manager plans for a while, and then tells everybody at once: each person gets one message with their own week, and what is
new, moved or gone since the last one stands out. Nobody gets a message when nothing has changed for them."""
from collections import defaultdict
from datetime import timedelta
from email.utils import formataddr

from odoo import _, api, fields, models
from odoo.tools import SQL
from odoo.tools.misc import format_date

KEPT = 30  # days, for shifts that are over


class WeekTold(models.Model):
    _name = "week.told"
    _description = "What Somebody Knows About a Shift"
    _order = "start, id"

    employee_id = fields.Many2one("hr.employee", required=True, ondelete="cascade")
    company_id = fields.Many2one(related="employee_id.company_id", store=True)
    model = fields.Char(required=True)
    shift = fields.Integer(required=True)  # only the number: what they know about a shift stays when the shift is deleted
    name = fields.Char(required=True)
    note = fields.Char()
    start = fields.Datetime(required=True, index=True)
    stop = fields.Datetime(required=True)

    _once = models.Constraint("UNIQUE (employee_id, model, shift)", "Everybody knows a shift once.")

    @api.autovacuum
    def _gc_over(self):
        self.sudo().search([("stop", "<", fields.Datetime.now() - timedelta(days=KEPT))], limit=10000).unlink()


class WeekPlanned(models.AbstractModel):
    _inherit = "week.planned"

    def _knows(self, person):
        """Whoever signs up for a shift, or gives one back, knows that themselves."""
        Told = self.env["week.told"].sudo()
        Told.search([("model", "=", self._name), ("shift", "in", self.ids), ("employee_id", "=", person.id)]).unlink()
        Told.create([self.env["week.schedule"]._as_told(shift, person) for shift in self.sudo() if person in shift.employee_ids])


class WeekSchedule(models.AbstractModel):
    _inherit = "week.schedule"

    def _as_told(self, shift, person):
        return {"employee_id": person.id, "model": shift._name, "shift": shift.id, "name": shift.name, "note": shift.note or False, "start": shift.start, "stop": shift.stop}

    def _news(self, first):
        """{person: [lines]} for everybody for whom something in this week is new. What is over already is no news. A shift that moved into
        another week counts in both of them, and once somebody was told, in neither."""
        start, stop = self._range(first)
        start, model = max(start, fields.Datetime.now()), self._shift_model()
        if stop <= start:
            return {}
        team, Told = self._team(), self.env["week.told"].sudo()
        here = [("start", ">=", start), ("start", "<", stop)]
        shifts = self._shifts().search([*here, ("employee_ids", "in", team.ids), *self._ours()])
        mine = [("employee_id", "in", team.ids), ("model", "=", model)]
        told = Told.search([*mine, *here]) | Told.search([*mine, ("shift", "in", shifts.ids)])
        shifts |= self._shifts().search([("id", "in", told.mapped("shift")), ("start", ">=", start)])
        known, lines = {(one.employee_id.id, one.shift): one for one in told}, defaultdict(list)
        for shift in shifts:
            for person in shift.employee_ids & team:
                before = known.pop((person.id, shift.id), None)
                if not before and not start <= shift.start < stop:
                    continue
                moved = before and (before.start, before.stop) != (shift.start, shift.stop)
                same = before and not moved and (before.name, before.note or "") == (shift.name, shift.note or "")
                lines[person].append({"what": "same" if same else "new" if not before else "moved" if moved else "changed", "shift": shift.id, "name": shift.name, "note": shift.note or "",
                                      "start": shift.start, "stop": shift.stop, "was": (before.start, before.stop) if moved else None})
        for (_person, number), before in known.items():
            lines[before.employee_id].append({"what": "gone", "shift": number, "name": before.name, "note": "", "start": before.start, "stop": before.stop, "was": None})
        return {person: sorted(lines[person], key=lambda line: (line["start"], line["shift"])) for person in team if any(line["what"] != "same" for line in lines[person])}

    def _way_to(self, person):
        """A login gets a message in Odoo, or by email if they chose that in their preferences. Everybody else gets an email, if there is an address."""
        return "odoo" if person.user_id.active else "email" if (person.work_email or "").strip() else ""

    def _said_line(self, line):
        """One line as the message and the window show it."""
        def when(start, stop):
            return f"{format_date(self.env, self._local(start).date(), date_format='EEE, MMM d')}, {self._hours_text(start, stop)}"
        return {"what": line["what"], "when": when(line["start"], line["stop"]), "text": " · ".join(filter(None, (line["name"], line["note"]))), "was": line["was"] and when(*line["was"]) or "", "color": self._color(line["name"])}

    @api.model
    def news(self, first):
        """What the window "Tell the team" shows before anything goes out."""
        self._boss_only()
        return [{"id": person.id, "name": person.name, "way": self._way_to(person), "me": person.user_id == self.env.user,
                 "lines": [self._said_line(line) for line in lines if line["what"] != "same"]} for person, lines in self._news(first).items()]

    @api.model
    def news_count(self, first):
        """The number on the button: people who would get a message."""
        self._boss_only()
        return sum(bool(self._way_to(person)) and person.user_id != self.env.user for person in self._news(first))

    @api.model
    def tell(self, first, words=""):
        """One message for everybody for whom something is new. Returns how many went out, and who has neither a login nor an email address: they
        stay on the list, because they don't know it yet."""
        self._boss_only()
        # Of two managers who press at the same moment, one waits here, and is then asked again with what the other one has told in sight.
        self.env.cr.execute(SQL("UPDATE res_company SET write_date = write_date WHERE id IN %s", self.env.companies._ids), log_exceptions=False)
        sent, left, now, words = 0, [], [], (words or "").strip()[:1000]
        first = fields.Date.to_date(first)
        for person, lines in self._news(first).items():
            way = self._way_to(person)
            if not way:
                left.append(person.name)
                continue
            if person.user_id != self.env.user:  # they planned it themselves
                self._send_week(person, way, first, lines, words)
                sent += 1
            now.append((person, lines))
        Told = self.env["week.told"].sudo()
        for person, lines in now:
            Told.search([("employee_id", "=", person.id), ("model", "=", self._shift_model()), ("shift", "in", [line["shift"] for line in lines])]).unlink()
        Told.create([{"employee_id": person.id, "model": self._shift_model(), **{name: line[name] or False for name in ("shift", "name", "note", "start", "stop")}}
                     for person, lines in now for line in lines if line["what"] != "gone"])
        return {"sent": sent, "left": left}

    def _send_week(self, person, way, first, lines, words):
        """In the language of whoever reads it, and by the clock of the company."""
        login, me = person.user_id, self.env.user
        here = self.with_company(person.company_id).with_context(lang=(login or person.company_id).partner_id.lang or self.env.lang)
        week = " – ".join(format_date(here.env, day, date_format="MMM d") for day in (first, first + timedelta(days=6)))
        known = self.env["week.told"].sudo().search_count([("employee_id", "=", person.id)], limit=1)
        subject = here.env._("Your shifts, %s", week) if not known else here.env._("Your shifts have changed, %s", week)
        rows = [here._said_line(line) for line in lines]
        body = here.env["ir.qweb"]._render("week_schedule.told", {
            "name": person.name.split(" ")[0], "subject": subject, "words": words, "rows": [row for row in rows if row["what"] != "gone"], "gone": [row for row in rows if row["what"] == "gone"],
            "known": known, "boss": me.name, "link": f"{self.env['ir.config_parameter'].sudo().get_str('web.base.url')}/odoo/week-schedule" if way == "odoo" else ""})
        if way == "odoo":
            self.env["mail.thread"].sudo().message_notify(partner_ids=login.partner_id.ids, subject=subject, body=body, author_id=me.partner_id.id)
            return
        self.env["mail.mail"].sudo().create({
            "subject": subject, "body_html": body, "email_to": formataddr((person.name, person.work_email.strip())), "auto_delete": True,
            "email_from": person.company_id.email_formatted or me.email_formatted, "reply_to": me.email_formatted or person.company_id.email_formatted})
        self.env.ref("mail.ir_cron_mail_scheduler_action").sudo()._trigger()
