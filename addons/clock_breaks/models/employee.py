"""The break button and the reminder.

What the button said and what is true are two things: a page can be hours old, and people tap twice. So the server always looks first.
"Start my break" never clocks anybody in, and "I'm back" never clocks anybody out."""
import logging
import re
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_time

from .rules import due, shifts

FORGOTTEN = timedelta(hours=14)  # a clock that runs longer was most likely forgotten: no reminder at night
_logger = logging.getLogger(__name__)


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    # ------------------------------------------------------------ who is on a break?
    def _breaks_now(self):
        """{employee id: {"kind": "meal" or "rest", "since", "minutes": how long it is meant to be}} for those who are on a break right now."""
        now, people, found = fields.Datetime.now(), self.sudo(), {}
        for person, stretches in people.env["hr.attendance"]._stretches(people, now - timedelta(hours=12)).items():
            company, last = people.browse(person).with_prefetch(people.ids).company_id, stretches[-1]
            if last.stop and last.to_break and now - last.stop < company._break_rules()[2]:
                found[person] = {"kind": "meal", "since": last.stop, "minutes": company.break_meal_minutes}
        for rest in people.env["clock.rest"].search([("employee_id", "in", people.ids), ("stop", "=", False), ("attendance_id.check_out", "=", False)]):
            found[rest.employee_id.id] = {"kind": "rest", "since": rest.start, "minutes": rest.company_id.break_rest_minutes}
        return found

    def _break_over_since(self):
        """{employee id: since when they are at work again} for those who were away for a break in this shift. The clock itself only knows since when
        it runs, and "in since" that time would sound like the beginning of their day."""
        now, people, found = fields.Datetime.now(), self.sudo(), {}
        for person, stretches in people.env["hr.attendance"]._stretches(people, now - timedelta(days=1)).items():
            shift = shifts(stretches, people.browse(person).with_prefetch(people.ids).company_id._break_rules()[2])[-1]
            if len(shift) > 1 and not shift[-1].stop:
                found[person] = shift[-1].start
        return found

    def _break_kinds(self):
        """The breaks that this person can start with the button."""
        self.ensure_one()
        company = self.sudo().company_id
        # With Odoo's "Single Check-In", nobody can clock out by hand, so there is no time off the clock either.
        once = company.single_check_in and not self.sudo().version_id._is_flexible()
        return [kind for kind, there in (("meal", company.break_meal and not once), ("rest", company.break_rest)) if there]

    def _break_state(self):
        """What the clock has to know to show the right buttons."""
        self.ensure_one()
        company, on = self.sudo().company_id, self._breaks_now().get(self.id)
        return {
            "kinds": self._break_kinds(), "meal": company.break_meal_minutes, "rest": company.break_rest_minutes,
            "on": on and {**on, "since": fields.Datetime.to_string(on["since"])}, "now": fields.Datetime.to_string(fields.Datetime.now()),
        }

    # ------------------------------------------------------------ the button
    def _break_press(self, want, told=None, picture=None):
        """"want" is what the button said: "meal", "rest", "back", or "home" for whoever leaves from a break. "told" and "picture" are what the
        clock knows (from the phone or from the tablet), as in Odoo's own _attendance_action_change. What that one has to say comes back."""
        self.ensure_one()
        # Two taps at once: the second one waits here for the first, and then Odoo starts it again, with what the first one did.
        self.env.cr.execute("UPDATE hr_employee SET id = id WHERE id = %s", [self.id])
        me = self.sudo()
        at_work, on = me.attendance_state == "checked_in", me._breaks_now().get(me.id, {}).get("kind")
        rest, said = me.env["clock.rest"].search([("employee_id", "=", me.id), ("stop", "=", False)]), False
        if want in ("meal", "rest") and want != on:
            if want not in me._break_kinds():
                raise UserError(_("This break isn't there any more. Please load the page again."))
            if not at_work:
                raise UserError(_("You're not clocked in, so there is no break to start."))
            rest._end()
            rest.flush_recordset(["stop"])  # the ended break reaches the database before a new one starts, or the "one running" rule fights it
            if want == "meal":
                me._attendance_action_change({**(told or {}), "break": True})
            else:
                rest.create({"employee_id": me.id, "attendance_id": me.last_attendance_id.id, "start": fields.Datetime.now()})
        elif want == "back" and rest:
            rest._end()
        elif want == "back" and not at_work:
            marked, since = me._break_left()
            if not marked:
                raise UserError(_("You're clocked out. If you're at work, press “Check in”."))
            marked._break_over(since, fields.Datetime.now())
            said = me._attendance_action_change(told, picture)
        elif want == "home":
            if at_work:
                raise UserError(_("You're at work, and the clock is running. If you're going home now, press “Check out”."))
            marked, _since = me._break_left()
            if not marked:
                raise UserError(_("You're clocked out already."))
            marked.out_break = False
        me.invalidate_recordset()
        return said

    def _break_left(self):
        """(the entry with the mark, when they left), if the last thing that this person did was to go on a break."""
        stretches = self.env["hr.attendance"].sudo()._stretches(self, fields.Datetime.now() - timedelta(days=14)).get(self.id, [])
        last = stretches[-1] if stretches and stretches[-1].stop and stretches[-1].to_break else None
        return self.env["hr.attendance"].sudo().browse(last.ids if last else []).filtered("out_break"), last and last.stop

    # ------------------------------------------------------------ the reminder
    @api.model
    def _cron_break_remind(self):
        """Every five minutes: whoever has to go on a meal break soon hears it, once."""
        now, Hours = fields.Datetime.now(), self.env["hr.attendance"].sudo()
        for company in self.env["res.company"].sudo().search([("break_meal", "=", True), ("break_remind", "=", True)]):
            limit, least, gone = company._break_rules()
            running = Hours.search([("check_out", "=", False), ("check_in", ">", now - FORGOTTEN), ("employee_id.company_id", "=", company.id), ("employee_id.user_id", "!=", False)])
            for number, stretches in Hours._stretches(running.employee_id, now - timedelta(days=1)).items():
                shift = shifts(stretches, gone)[-1]
                latest = due(shift, now, limit, least)
                if not latest or not latest - timedelta(minutes=company.break_ahead) <= now < latest + timedelta(hours=1):
                    continue
                person, entry = self.sudo().browse(number), Hours.browse(shift[-1].ids[-1])
                if "meal" not in person._break_kinds():
                    continue  # they have no button for it
                # It tries every five minutes. If it still doesn't work when the break is due, a human has to say it.
                if not person._break_try(person._break_tell, entry, latest, company) and now >= latest:
                    person._break_try(person._break_tell_manager, entry, latest, company)

    def _break_try(self, tell, entry, latest, company):
        """One that fails must not keep the others from hearing it, and Odoo switches off a job that fails too often."""
        try:
            with self.env.cr.savepoint():
                entry.break_told = True
                tell(latest, company)
            return True
        except Exception:
            _logger.exception("No message about the meal break of employee %s", self.id)
            return False

    def _break_tell(self, latest, company):
        """In the open page at once, and as a message: in the inbox, by email or on the phone, however they get their messages from Odoo."""
        user = self.user_id
        me = self.with_context(lang=user.lang or company.partner_id.lang)
        title = me.env._("Your meal break is due by %s", me._break_when(latest, company, user))
        text = me.env._("By then you've worked %(hours)s hours without one. Press “Start my break” at the clock, and take %(minutes)s minutes.",
                        hours=f"{company.break_due:g}", minutes=company.break_meal_minutes)
        user._bus_send("simple_notification", {"title": title, "message": me.env._("Press “Start my break” at the clock."), "type": "warning", "sticky": True})
        me._break_message(user, title, text, company)

    def _break_tell_manager(self, latest, company):
        """The reminder of this person doesn't go out, and nobody would know."""
        everything = self.env.ref("hr_attendance.group_hr_attendance_manager").all_user_ids.filtered(lambda user: company in user.company_ids)
        for user in self.attendance_manager_id or everything:
            me = self.with_context(lang=user.lang or company.partner_id.lang)
            title = me.env._("%(name)s: the meal break is due by %(when)s", name=self.name, when=me._break_when(latest, company, user))
            me._break_message(user, title, me.env._("The reminder couldn't be sent. Please tell them yourself. The server's log says what went wrong."), company)

    def _break_when(self, latest, company, user):
        """By the clock of whoever reads it: theirs, then that of the person it is about, then the company's. UTC only says that nobody chose one."""
        zone = next((name for name in (user.tz, self.tz, company.tz) if name and name != "UTC"), "UTC")
        return re.sub(r"^0(?=\d)", "", format_time(self.env, latest, tz=zone, time_format="short"))

    def _break_message(self, user, title, text, company):
        self.env["mail.thread"].message_notify(partner_ids=user.partner_id.ids, subject=title, body=text, author_id=company.partner_id.id, email_from=company.email_formatted)
