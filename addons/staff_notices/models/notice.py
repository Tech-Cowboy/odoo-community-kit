"""A notice, as its manager sees it: the words, for whom, how long, and who has read it. People never see this record. They see its version
(version.py), each on their own line (reader.py)."""
import logging
from datetime import UTC, datetime, time, timedelta

from psycopg2 import OperationalError

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain

from .version import WORDS

_logger = logging.getLogger(__name__)
FIXED = ("company_id", "who", "department_ids", "employee_ids", "start", "by_email", "by_text")  # once it is sent
REMIND_EVERY = timedelta(hours=4)
BY_ITSELF = {"day": 1, "two": 2, "week": 7}  # days between two reminders nobody has to press a button for
MOST = 5  # of those to one person. Whoever hasn't read it by then needs a word from a human being


class StaffNotice(models.Model):
    _name = "staff.notice"
    _inherit = ["staff.notice.words", "staff.notice.reach"]
    _description = "Notice"
    _order = "id desc"
    _check_company_auto = True

    def _in_a_week(self):
        """A notice without an end would still be put before somebody who starts next summer."""
        zone = self._zone(self.env.company, self.env.user)
        day = datetime.now(zone).date() + timedelta(days=7)
        return datetime.combine(day, time(23, 59), zone).astimezone(UTC).replace(tzinfo=None)

    company_id = fields.Many2one("res.company", "Company", required=True, index=True, default=lambda self: self.env.company)
    company_name = fields.Char(related="company_id.name")
    author_id = fields.Many2one("res.users", "Written by", readonly=True, copy=False, default=lambda self: self.env.user, ondelete="set null")
    who = fields.Selection([("all", "Everybody"), ("departments", "Departments"), ("some", "Some people")], "For", required=True, default="all")
    department_ids = fields.Many2many("hr.department", string="Which departments", check_company=True)
    employee_ids = fields.Many2many("hr.employee", string="Which people", check_company=True)
    for_whom = fields.Char("For whom", compute="_compute_for_whom")
    start = fields.Datetime("From", copy=False)
    until = fields.Datetime("Until", copy=False, default=_in_a_week)
    by_email = fields.Boolean("Also by email", default=True)
    by_text = fields.Boolean("Also as a text")
    remind = fields.Selection([("no", "Only when I press the button"), ("day", "Every day"), ("two", "Every two days"), ("week", "Every week")],
                              "Remind whoever is missing", required=True, default="no", copy=True)
    state = fields.Selection([("draft", "Draft"), ("out", "Sent")], default="draft", required=True, readonly=True, copy=False, index=True)
    changing = fields.Boolean("Being changed", readonly=True, copy=False)
    version_id = fields.Many2one("staff.notice.version", "What people see", readonly=True, copy=False)
    version_ids = fields.One2many("staff.notice.version", "notice_id", "Versions", readonly=True)
    version_number = fields.Integer(related="version_id.number")
    status = fields.Selection([("draft", "Draft"), ("planned", "Planned"), ("out", "Running"), ("over", "Over")], compute="_compute_status")

    reader_ids = fields.One2many("staff.notice.reader", "notice_id", readonly=True)
    missing_ids = fields.One2many("staff.notice.reader", "notice_id", "Who is missing", readonly=True,
                                  domain=[("current", "=", True), ("read_on", "=", False), ("employee_id.active", "=", True)])
    done_ids = fields.One2many("staff.notice.reader", "notice_id", "Who has read it", readonly=True, domain=[("current", "=", True), ("read_on", "!=", False)])
    earlier_ids = fields.One2many("staff.notice.reader", "notice_id", "Who had read an earlier wording", readonly=True, domain=[("current", "=", False)])
    asked = fields.Integer("People", compute="_compute_counts")
    done = fields.Integer("Have read it", compute="_compute_counts")
    missing = fields.Integer("Are missing", compute="_compute_counts")

    # Before it is sent: whom it reaches, and what that costs. Afterwards the same for a reminder, which only goes to those who are missing
    people = fields.Integer("People it goes to", compute="_compute_reach")
    with_login = fields.Integer("At the top of Odoo", compute="_compute_reach")
    emails = fields.Integer("Emails", compute="_compute_reach")
    text_people = fields.Integer("People who said yes to texts", compute="_compute_reach")
    texts = fields.Integer("Texts", compute="_compute_reach")
    unreached = fields.Char("Nothing reaches", compute="_compute_reach")
    too_late = fields.Char("The text would come too late for", compute="_compute_reach")
    texts_mode = fields.Selection(related="company_id.notice_texts")
    only_here = fields.Boolean("The links only open on this computer", compute="_compute_only_here")

    _dates = models.Constraint("CHECK (until IS NULL OR start IS NULL OR until >= start)", "The end has to be later than the start.")

    # ---- what may be typed -------------------------------------------------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        """A new notice is a draft of whoever writes it. Also for a program that talks to Odoo directly."""
        if not self.env.su:
            typed = {*WORDS, *FIXED, "until", "remind"}
            vals_list = [{name: value for name, value in vals.items() if name in typed} for vals in vals_list]
            context = {key: value for key, value in self.env.context.items() if not key.startswith("default_") or key.removeprefix("default_") in typed}
            self = self.with_context(context)  # noqa: PLW0642
        return super().create(vals_list)

    def write(self, vals):
        """The page shows what can't be changed any more as fixed. This is for everything that doesn't go through the page."""
        if not self.env.su:
            for notice in self:
                free = {"until", "remind"} | (set(WORDS) | set(FIXED) if notice.state == "draft" else set(WORDS) if notice.changing else set())
                if fixed := set(vals) - free:
                    names = ", ".join(self._fields[name]._description_string(self.env) if name in self._fields else name for name in sorted(fixed))
                    raise UserError(_("This can't be changed any more, or not like this: %s", names))
        done = super().write(vals)
        if not self.env.su:
            self.check_access("write")  # nobody moves a notice into a company they can't see
        if "until" in vals:
            self.filtered(lambda notice: notice.state == "out")._wake()
        return done

    @api.ondelete(at_uninstall=False)
    def _unlink_unless_read(self):
        if any(notice.sudo().reader_ids.filtered("read_on") for notice in self):
            raise UserError(_("Somebody has confirmed this notice, so it can't be deleted. Take it down instead: then nobody sees it any more, and the list of who has read it stays."))

    # ---- where it stands ---------------------------------------------------------------------------------------------------------------
    @api.model
    def _running(self):
        now = fields.Datetime.now()
        return Domain("state", "=", "out") & Domain("start", "<=", now) & (Domain("until", "=", False) | Domain("until", ">", now))

    def _is_running(self):
        return self.status == "out"

    @api.depends("state", "start", "until")
    def _compute_status(self):
        now = fields.Datetime.now()
        for notice in self:
            if notice.state == "draft":
                notice.status = "draft"
            elif notice.until and notice.until <= now:
                notice.status = "over"
            else:
                notice.status = "planned" if notice.start and notice.start > now else "out"

    @api.depends("reader_ids.read_on", "reader_ids.current", "reader_ids.employee_id.active")
    def _compute_counts(self):
        """Whoever left without having read it is not missing any more."""
        rows = self.env["staff.notice.reader"].sudo()._read_group(
            Domain("notice_id", "in", self.ids) & Domain("current", "=", True) & (Domain("read_on", "!=", False) | Domain("employee_id.active", "=", True)),
            ["notice_id"], ["__count", "read_on:count"])
        counts = {notice.id: (asked, done) for notice, asked, done in rows}
        for notice in self:
            notice.asked, notice.done = counts.get(notice.id, (0, 0))
            notice.missing = notice.asked - notice.done

    # ---- for whom ----------------------------------------------------------------------------------------------------------------------
    @api.depends("who", "department_ids", "employee_ids")
    def _compute_for_whom(self):
        for notice in self:
            if notice.who == "all":
                notice.for_whom = _("Everybody")
            else:
                notice.for_whom = self._some_names(notice.department_ids if notice.who == "departments" else notice.employee_ids)

    @api.model
    def _some_names(self, records, most=5):
        """Names for a sentence, and not all 300 of them."""
        names = ", ".join(records[:most].mapped("name"))
        return _("%(names)s and %(count)s more", names=names, count=len(records) - most) if len(records) > most else names

    def _people(self):
        """Everybody it is meant for, as far as whoever asks may see them. The one who wrote it knows it already."""
        self.ensure_one()
        meant = Domain("company_id", "=", self.company_id.id)
        if self.who == "departments":
            meant &= Domain("department_id", "child_of", self.department_ids.ids)
        elif self.who == "some":
            return self.env["hr.employee"].search(meant & Domain("id", "in", self.employee_ids.ids))
        return self.env["hr.employee"].search(meant).filtered(lambda person: not person.user_id or person.user_id != self.author_id)

    def _texts_on(self):
        return self.by_text and self.company_id.sudo().notice_texts != "off"

    def _ways(self, people):
        """Who of them gets it at the top of Odoo, by email, as a text, and who by nothing at all."""
        login = people.filtered(self._login_of) if self.company_id.sudo().notice_bar else people.browse()
        email = people.filtered(self._email_of) if self.by_email else people.browse()
        text = people.filtered(self._number_of) - self._too_late(people) if self._texts_on() else people.browse()
        return login, email, text, people - login - email - text

    def _too_late(self, people):
        """At night a text waits for the morning. These people would never get theirs, because the notice is over by then."""
        if not self._texts_on() or not self.until:
            return people.browse()
        now = fields.Datetime.now()
        when, company = max(self.start or now, now), self.company_id
        return people.filtered(lambda person: self._number_of(person) and self._daytime(when, company, self._zone(person, company, self.author_id)) >= self.until)

    @api.depends("name", "who", "department_ids", "employee_ids", "by_email", "by_text", "company_id", "state", "missing_ids", "start", "until")
    def _compute_reach(self):
        for notice in self:
            people = notice._people() if notice.state == "draft" else notice.missing_ids.employee_id
            login, email, text, nobody = notice._ways(people)
            late = notice._too_late(people)
            notice.people, notice.with_login, notice.emails, notice.text_people = len(people), len(login), len(email), len(text)
            notice.texts = self.env["staff.notice.message"]._texts_for(notice, text)
            notice.unreached, notice.too_late = self._some_names(nobody - late), self._some_names(late)

    def _compute_only_here(self):
        """A link that starts with "localhost" opens on this computer and on no phone."""
        address = self.env["ir.config_parameter"].sudo().get_str("web.base.url")
        self.only_here = any(name in address for name in ("//localhost", "//127.", "//0.0.0.0"))

    # ---- the buttons -------------------------------------------------------------------------------------------------------------------
    def action_send(self):
        self.ensure_one()
        self.check_access("write")
        if self.state != "draft":
            return self._note("info", _("It has already been sent."))
        now = fields.Datetime.now()
        start = max(self.start or now, now)
        if self.until and self.until <= start:
            raise UserError(_("It would be over before it starts. Please choose a later end."))
        if not (people := self._people()):
            raise UserError(_("Nobody would get this. Please choose for whom it is."))
        notice = self.sudo()
        notice._first_come({"state": "out", "start": start})
        notice.version_id = self._new_version()
        if start > now:
            notice._wake(start)
            return self._note("success", _("It is planned. %(count)s people get it on %(when)s.", count=len(people), when=self._clock(start, self._zone(self.env.user, self.company_id))))
        notice._give()
        return self._note("success", _("It is out. Emails and texts follow within the next minutes."))

    def action_change(self):
        """Only the manager's sheet can be written on again. People keep seeing the old words until the new ones are sent."""
        self.check_access("write")
        self.filtered(lambda notice: notice.status in ("planned", "out")).sudo().changing = True

    def action_keep(self):
        """Leave it as it was."""
        self.check_access("write")
        for notice in self.sudo().filtered("changing"):
            notice.with_context(notice_copy=True).write({**notice.version_id._words(), "changing": False})

    def action_send_change(self):
        """New words are a new version. Who has confirmed the old one is asked again, and what they had confirmed is kept."""
        self.ensure_one()
        self.check_access("write")
        if not self.changing:
            return False
        notice = self.sudo()
        if notice._says_the_same(notice.version_id):
            raise UserError(_("Nothing is different yet. Change the words first, or leave it as it was."))
        notice._first_come({"changing": False})
        notice.version_id = self._new_version()
        notice._ask_again()
        return self._note("success", _("Changed. Everybody is asked to read it again."))

    def action_remind(self):
        """Only those who are missing, and nobody more often than every few hours. Who can't be reached is named, not counted as reminded."""
        self.ensure_one()
        self.check_access("write")
        if not self._is_running():
            raise UserError(_("Only a notice that is running can be reminded of."))
        missing, now = self.sudo().missing_ids, fields.Datetime.now()
        if not missing:
            raise UserError(_("Everybody has read it already."))
        nobody = self.sudo()._ways(missing.employee_id)[-1]
        by_hand = _("Nothing reaches %s. Please tell them yourself.", self._some_names(nobody)) if nobody else ""
        missing = missing.filtered(lambda reader: reader.employee_id not in nobody)
        if not missing:
            raise UserError(by_hand)
        late = missing.filtered(lambda reader: not reader._was_told_after(now - REMIND_EVERY))
        if not late:
            again = min(missing.mapped("told_on")) + REMIND_EVERY
            raise UserError(_("They were told less than 4 hours ago. You can remind them from %s on.", self._clock(again, self._zone(self.env.user, self.company_id))))
        late._tell(again=True)
        return self._note("success", f"{_('Reminded: %s.', self._some_names(late.employee_id))} {by_hand}".strip())

    def action_end(self):
        """Nobody is asked any more, and the links lead nowhere. A notice that hasn't started yet is a draft again."""
        self.check_access("write")
        for notice in self.sudo().filtered(lambda one: one.state == "out"):
            if notice.status == "planned":
                notice.version_ids.unlink()
                notice.write({"state": "draft", "changing": False})
            elif notice.status == "out":
                notice.write({"until": fields.Datetime.now(), "changing": False})
                notice.reader_ids.employee_id.user_id._bus_send("staff_notices.waiting", {})

    # ---- behind the buttons ------------------------------------------------------------------------------------------------------------
    def _note(self, kind, message):
        return {"type": "ir.actions.client", "tag": "display_notification", "params": {
            "type": kind, "message": message, "next": {"type": "ir.actions.client", "tag": "soft_reload"}}}

    def _first_come(self, vals):
        """Two people press the same button at the same moment. This goes to the database before anything else, so the second one has to wait
        here. Then Odoo starts over for them, and they are told that it is done already."""
        self.write(vals)
        self.flush_recordset()

    def _new_version(self):
        number = max(self.sudo().version_ids.mapped("number"), default=0) + 1
        return self.env["staff.notice.version"].sudo().with_context(notice_copy=True).create({
            **self._words(), "notice_id": self.id, "number": number, "written_by_id": self.env.uid})

    def _give(self):
        """A line for everybody who is meant and has none yet: at the start, and later for whoever is new."""
        self.ensure_one()
        if not (new := self._people() - self.reader_ids.filtered("current").employee_id):
            return
        earlier = {line.employee_id: line.key for line in self.reader_ids}  # somebody was archived while the words changed, and is back now
        self._first_come({"state": "out"})  # a manager who changes the words at this moment has to wait, or the new ones would keep the old words
        self.env["staff.notice.reader"].create([{
            "notice_id": self.id, "version_id": self.version_id.id, "employee_id": person.id, **({"changed": True, "key": earlier[person]} if person in earlier else {}),
        } for person in new])._tell()

    def _ask_again(self):
        """Who hasn't confirmed yet gets the new words on the same line. Who has, gets a new line, and the old one stays as it is."""
        self.ensure_one()
        before = self.reader_ids.filtered("current")
        done = before.filtered("read_on")
        (before - done).write({"version_id": self.version_id.id, "changed": True})
        done.current = False
        self.env.flush_all()  # only one line of each person counts, and the database looks at that
        new = self.env["staff.notice.reader"].create([{
            "notice_id": self.id, "version_id": self.version_id.id, "employee_id": reader.employee_id.id, "changed": True, "key": reader.key,
        } for reader in done if reader.employee_id.active])
        ((before - done).filtered(lambda reader: reader.employee_id.active) + new)._tell()

    def _remind_by_itself(self, now):
        """Whoever is missing hears of it again after the days the manager chose, at about the same time of day and never at night. Who was
        out of reach at first, and has an address by now, gets it here as well."""
        self.ensure_one()
        if not (days := BY_ITSELF.get(self.remind)):
            return
        missing = self.missing_ids.filtered(lambda reader: reader.reminders < MOST and (not reader.told_on or reader.told_on.replace(minute=0, second=0) + timedelta(days=days) <= now))
        if missing:
            nobody = self._ways(missing.employee_id)[-1]
            missing.filtered(lambda reader: reader.employee_id not in nobody and self._daytime(now, self.company_id, self._zone(reader.employee_id, self.company_id, self.author_id)) == now)._tell(again=True)

    def _wake(self, when=None):
        self.env.ref("staff_notices.cron_notices").sudo()._trigger(when)

    @api.model
    def _cron_notices(self):
        """Starts what was planned, finds whoever is new, reminds whoever is missing, and sends the emails and texts."""
        now = fields.Datetime.now()
        for notice in self.search(self._running()):
            try:
                with self.env.cr.savepoint():
                    notice._give()
                    notice._remind_by_itself(now)
            except OperationalError:  # a manager is changing it at this very moment. The emails still go out, and this one gets its turn right after
                self._wake()
            except UserError:  # one notice that can't be given out must not stop the others
                _logger.exception("Notices: %s could not be given out", notice.id)
        self.env["ir.cron"]._commit_progress()
        self.env["staff.notice.message"]._send_waiting()
