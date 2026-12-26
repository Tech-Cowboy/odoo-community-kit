"""A pay sheet: one pay period, and who worked how long in it. A manager looks at it, puts right what is wrong, and approves it. From then
on its numbers stay as they are, and it says when something was changed afterwards. Paying people, with taxes and all, happens elsewhere."""
import json
from datetime import timedelta
from hashlib import sha256

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import format_date, format_datetime

from .hours import as_clock
from .settings import RULES, WEEKDAYS

ONLY_BY_BUTTON = {"state", "approved_by_id", "approved_on", "rule", "week_start", "tz", "issues"}


class PaySheet(models.Model):
    _name = "pay.sheet"
    _description = "Pay Sheet"
    _order = "first desc, id desc"

    name = fields.Char("Pay period", compute="_compute_name")
    first = fields.Date("First day", required=True, default=lambda self: self._next_days()[0])
    last = fields.Date("Last day", required=True, default=lambda self: self._next_days()[1])
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    state = fields.Selection([("open", "Open"), ("approved", "Approved")], default="open", required=True, readonly=True, copy=False, index=True)
    approved_by_id = fields.Many2one("res.users", "Approved by", readonly=True, copy=False)
    approved_on = fields.Datetime(readonly=True, copy=False)

    # How it was worked out. Kept here, so that an approved sheet stays the same when a setting changes.
    rule = fields.Selection(RULES, "Overtime rule", readonly=True, copy=False)
    week_start = fields.Selection(WEEKDAYS, readonly=True, copy=False)
    tz = fields.Char("Time zone", readonly=True, copy=False)
    issues = fields.Json(readonly=True, copy=False)  # what to look at: [{"employee", "day", "kind", "minutes", "ids", "seen"}]

    line_ids = fields.One2many("pay.sheet.line", "sheet_id", readonly=True)
    people = fields.Integer("People", compute="_compute_totals")
    worked_hours = fields.Float("Worked", compute="_compute_totals")
    overtime_hours = fields.Float("Overtime", compute="_compute_totals", help="Overtime and double time together.")
    off_hours = fields.Float("Time off", compute="_compute_totals")
    to_check = fields.Integer("To look at", compute="_compute_to_check")
    early = fields.Boolean(compute="_compute_status", help="The last day is not over yet, so there will be more hours.")
    status = fields.Char(compute="_compute_status")
    sheet = fields.Json(compute="_compute_sheet")  # everything that the screen shows
    shown = fields.Char(compute="_compute_shown")  # which numbers that were. "Approve" brings it back.

    _in_order = models.Constraint("CHECK (last >= first)", "The last day comes after the first day.")
    # The database looks after this itself. If two people make the same pay sheet at the same moment, neither of them can see the other's yet.
    _no_day_twice = models.Constraint("EXCLUDE USING gist (int4range(company_id, company_id, '[]') WITH =, daterange(first, last, '[]') WITH &&)",
                                      "Some of these days are on another pay sheet already. Nobody should be paid for them twice.")

    # ------------------------------------------------------------ what it is called, and how it stands
    @api.model
    def _next_days(self):
        """The pay period after the newest sheet. Without one, the last period that is over."""
        company, one = self.env.company, timedelta(days=1)
        newest = self.search([("company_id", "=", company.id)], order="last desc", limit=1)
        long = {"week": timedelta(days=7), "two_weeks": timedelta(days=14), "month": relativedelta(months=1)}.get(company.pay_period)
        if not long:  # twice a month: up to the 15th, and the rest
            first = newest.last + one if newest else (self._today() - timedelta(days=15)).replace(day=1)
            return first, first.replace(day=15) if first.day < 16 else first + relativedelta(day=31)
        if newest:
            first = newest.last + one
        elif company.pay_period == "month":
            first = self._today().replace(day=1) - long
        else:
            first = self._today() - timedelta(days=(self._today().isoweekday() - int(company.pay_week_start)) % 7) - long
        return first, first + long - one

    @api.depends("first", "last")
    def _compute_name(self):
        for sheet in self:
            days = [format_date(self.env, day, date_format="MMM d") for day in (sheet.first, sheet.last) if day]
            sheet.name = _("%(first)s to %(last)s", first=days[0], last=days[1]) if len(days) == 2 else _("Pay sheet")

    @api.depends("line_ids.days")
    def _compute_totals(self):
        for sheet in self:
            regular, overtime, double, off = (sum(parts) for parts in zip([0] * 4, *(line._minutes() for line in sheet.line_ids)))
            sheet.people, sheet.worked_hours = len(sheet.line_ids), (regular + overtime + double) / 60
            sheet.overtime_hours, sheet.off_hours = (overtime + double) / 60, off / 60

    @api.depends("issues")
    def _compute_to_check(self):
        for sheet in self:
            sheet.to_check = len(sheet.issues or [])

    @api.depends("state", "last")
    def _compute_status(self):
        for sheet in self:
            sheet.early = bool(sheet.last) and sheet.last >= sheet._today()
            sheet.status = _("Approved") if sheet.state == "approved" else _("Still running") if sheet.early else _("To approve")

    @api.constrains("first", "last")
    def _check_days(self):
        if any((sheet.last - sheet.first).days > 31 for sheet in self):
            raise UserError(_("A pay sheet is for one pay period, a month at most."))

    # ------------------------------------------------------------ who may change what
    def _check_may_be_written(self, names):
        """The buttons of a pay sheet write some fields. Nobody else does."""
        if not self.env.su and ONLY_BY_BUTTON & names:
            raise AccessError(_("Only the buttons of a pay sheet change this."))

    @api.model_create_multi
    def create(self, vals_list):
        defaults = {name.removeprefix("default_") for name in self.env.context if name.startswith("default_")}  # they would be filled in too
        self._check_may_be_written(defaults.union(*vals_list))
        sheets = super().create(vals_list)
        sheets._refresh()
        return sheets

    def write(self, vals):
        self._check_may_be_written(set(vals))
        if "company_id" in vals and set(self.company_id.ids) - {vals["company_id"]}:
            raise UserError(_("A pay sheet stays with its company. Make a new one for the other company."))
        moved = {"first", "last"} & set(vals)
        if moved:
            self._check_open()
        result = super().write(vals)
        if moved:
            self._refresh()
        return result

    @api.ondelete(at_uninstall=False)
    def _keep_approved(self):
        self._check_open()

    def _check_open(self):
        if "approved" in self.mapped("state"):
            raise UserError(_("This pay sheet is approved. Open it again first."))

    # ------------------------------------------------------------ buttons
    def action_refresh(self):
        self.check_access("write")
        self._refresh()

    def action_approve(self):
        self.ensure_one()
        self.check_access("write")
        self._check_open()
        shown = self.env.context.get("pay_sheet_shown") or self.shown
        self._refresh()
        if self.shown != shown:  # nobody should approve numbers that they have not seen
            return {"type": "ir.actions.client", "tag": "display_notification", "params": {
                "type": "warning", "sticky": True,
                "message": _("Something has changed since you opened this page. This is how it is now. Look at it once more, then approve."),
                "next": {"type": "ir.actions.client", "tag": "soft_reload"}}}
        blocked = [f"{issue['name']}, {issue['day']}: {issue['text']}" for issue in self._issues_in_words() if issue["must"]]
        if blocked:
            raise UserError(_("Put this right first, or somebody is paid wrong:\n%s", "\n".join(blocked)))
        if not self.line_ids:
            raise UserError(_("Nobody has hours or time off on these days."))
        self.sudo().write({"state": "approved", "approved_by_id": self.env.uid, "approved_on": fields.Datetime.now()})
        return None

    def action_reopen(self):
        self.check_access("write")
        self.sudo().write({"state": "open", "approved_by_id": False, "approved_on": False})
        self._refresh()

    def action_download(self):
        self.ensure_one()
        return {"type": "ir.actions.act_url", "url": f"/pay-sheet/{self.id}.csv", "target": "download"}

    # ------------------------------------------------------------ what the screen shows
    @api.depends("first", "last", "issues", "line_ids.days", "line_ids.kinds", "line_ids.premiums")
    def _compute_shown(self):
        """The days, the numbers and the questions in short: as soon as one of them is another one, so is this."""
        for sheet in self:
            questions = sorted([issue["employee"], issue["day"], issue["kind"], issue["minutes"]] for issue in sheet.issues or [])
            sheet.shown = sha256(json.dumps([str(sheet.first), str(sheet.last), sheet._numbers(), questions], sort_keys=True).encode()).hexdigest()

    @api.depends("state", "issues", "line_ids.days", "line_ids.kinds")
    @api.depends_context("uid", "lang")
    def _compute_sheet(self):
        """All in one piece, so that the screen has nothing to work out and nothing to fetch."""
        rules = dict(self._fields["rule"]._description_selection(self.env))
        weekdays = dict(self._fields["week_start"]._description_selection(self.env))
        for sheet in self:
            if not sheet.id or not sheet.rule and not sheet.week_start:
                sheet.sheet = False
                continue
            people = []
            for line in sheet.line_ids.sorted(lambda one: one.employee_id.sudo().name.lower()):
                person = line.employee_id.sudo()
                people.append({"id": person.id, "name": person.name, "job": person.job_title or "", "days": line.days, "total": line._minutes(),
                               "kinds": [f"{name} {as_clock(minutes)}" for name, minutes in (line.kinds or {}).items()], "premiums": line.premiums})
            sheet.sheet = {
                "days": [str(sheet.first + timedelta(days=number)) for number in range((sheet.last - sheet.first).days + 1)],
                "today": str(sheet._today()), "week_start": int(sheet.week_start), "people": people, "issues": sheet._issues_in_words(),
                "changes": sheet._changes(), "open": sheet.state == "open", "chosen": bool(sheet.rule),
                "rule": rules.get(sheet.rule or "none"), "week": weekdays.get(sheet.week_start), "tz": sheet.tz,
                "approved": sheet.state == "approved" and _("Approved by %(name)s, %(when)s", name=sheet.approved_by_id.sudo().name,
                                                             when=format_datetime(self.env, sheet.approved_on, dt_format="MMM d, h:mm a"))}
