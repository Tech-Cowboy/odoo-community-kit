"""What a pay sheet knows about Gusto: which draft its hours belong in, what would go there, and what went."""
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import format_date, format_datetime

# Our three kinds of hours, and what they are called in Gusto's API.
KINDS = ("Regular Hours", "Overtime", "Double overtime")


def number(hours):
    return f"{hours:.2f}".rstrip("0").rstrip(".")


class PaySheet(models.Model):
    _inherit = "pay.sheet"

    gusto_sent = fields.Json(copy=False, readonly=True)  # what the sheet said when the hours went, see _gusto_everybody
    gusto_sent_on = fields.Datetime("Sent to Gusto", copy=False, readonly=True)
    gusto_sent_by_id = fields.Many2one("res.users", copy=False, readonly=True)
    gusto_where = fields.Char(copy=False, readonly=True)  # the address, if it only went to the practice payroll
    gusto_todo = fields.Json(copy=False, readonly=True)  # what is left to do there by hand: [[name, what]]
    gusto_changed = fields.Boolean(compute="_compute_gusto_changed")
    gusto_card = fields.Html(compute="_compute_gusto_card", sanitize=False)

    @api.depends("gusto_sent", "gusto_sent_on", "state", "line_ids.days", "line_ids.kinds", "line_ids.premiums")
    def _compute_gusto_changed(self):
        """Opened again, or approved with something else than what was on it when the hours went. That goes for everybody: hours that somebody
        enters by hand there, and those of somebody new, are forgotten even more easily."""
        for sheet in self:
            sheet.gusto_changed = bool(sheet.gusto_sent_on) and (sheet.state != "approved" or sheet.gusto_sent != sheet._gusto_everybody())

    @api.depends("gusto_sent_on", "gusto_changed", "gusto_todo", "state")
    @api.depends_context("lang", "tz")
    def _compute_gusto_card(self):
        for sheet in self:
            sheet.gusto_card = sheet.gusto_sent_on and self.env["ir.qweb"]._render("pay_sheets_gusto.card", {
                "sheet": sheet, "who": sheet.gusto_sent_by_id.sudo().name, "todo": sheet.gusto_todo or [],
                "when": format_datetime(self.env, sheet.gusto_sent_on, dt_format="MMM d, h:mm a")})

    def _check_may_be_written(self, names):
        """Not with a new pay sheet either, or somebody could make one that says its hours are in Gusto."""
        super()._check_may_be_written(names)
        if not self.env.su and any(name.startswith("gusto_") for name in names):
            raise AccessError(_("Only sending changes this."))

    def _gusto_hours(self):
        """{our number of the person: [regular, overtime, double time]}. Gusto counts in decimals: 5:04 is 5.07."""
        return {str(line.employee_id.id): [round(minutes / 60, 2) for minutes in line._minutes()[:3]] for line in self.sudo().line_ids}

    def _gusto_everybody(self):
        """All that matters for pay, to notice a change: {our number of the person: [regular, overtime, double time, time off, meal breaks]}"""
        return {str(line.employee_id.id): [*line._minutes()[:3], line.kinds or {}, line.premiums] for line in self.sudo().line_ids}

    # ------------------------------------------------------------ before anything goes
    def action_gusto(self):
        """Show what would go, next to what is there now. Until somebody presses the button in that window, no hours change in Gusto."""
        self.ensure_one()
        self._gusto_check()
        company = self.company_id
        if window := company._gusto_to_connect():
            return window
        draft = self._gusto_draft()
        there = company._gusto("payroll", "prepare", draft["uuid"], "--confirm") or {}  # puts everybody on it, with the hours they have
        self.env["gusto.person"].sudo()._refresh(company, {row["employee_uuid"] for row in there.get("employee_compensations") or []})
        rows = self._gusto_rows(there, self._gusto_several_places())
        window = self.env["gusto.send"].sudo().create({
            "sheet_id": self.id, "payroll": draft["uuid"], "payday": draft.get("check_date"), "rows": rows, "everybody": self._gusto_everybody()})
        return {"type": "ir.actions.act_window", "name": _("Send hours to Gusto"), "res_model": "gusto.send", "res_id": window.id,
                "view_mode": "form", "target": "new"}

    def _gusto_check(self):
        self.check_access("write")
        if self.state != "approved":
            raise UserError(_("Approve the hours first. Only approved hours go to Gusto."))
        if self._changes():
            raise UserError(_("Hours changed after this was approved. Open it again, look at the new numbers and approve them first."))

    def _gusto_draft(self):
        """The payroll in Gusto for exactly these days, if it was not run yet."""
        self.ensure_one()
        first, last, today = self.first, self.last, fields.Date.context_today(self)
        rows = self.company_id._gusto("payroll", "list", "--processing-status", "unprocessed,processed",
                                      "--start-date", str(first - timedelta(days=35)), "--end-date", str(max(last, today) + timedelta(days=21))) or []
        days = lambda row: ((row.get("pay_period") or {}).get("start_date"), (row.get("pay_period") or {}).get("end_date"))
        same = [row for row in rows if days(row) == (str(first), str(last))]
        drafts = [row for row in same if not row.get("processed")]
        if len(drafts) == 1:
            return {**drafts[0], "uuid": drafts[0].get("payroll_uuid") or drafts[0]["uuid"]}
        if drafts:
            raise UserError(_("Gusto has more than one payroll for these days, so it is not clear where the hours belong. Enter them there this time."))
        if same:
            raise UserError(_("Payroll for these days was already run in Gusto. A correction needs an extra payroll there."))
        words = lambda row: _("%(first)s to %(last)s", first=format_date(self.env, days(row)[0]), last=format_date(self.env, days(row)[1]))
        waiting = [words(row) for row in rows if not row.get("processed") and all(days(row))]
        if waiting:
            raise UserError(_("Gusto has no payroll for exactly these days. The ones that wait there are for %s.", "; ".join(waiting)))
        raise UserError(_("Gusto has no payroll for these days."))

    def _gusto_several_places(self):
        """Who works at more than one place there. Hours cannot say where they were worked, and Gusto would count all of them at the main place,
        which can mean the wrong tax. Asked person by person, so only if the company has several places at all."""
        company = self.company_id
        places = [one for one in (company._gusto("company", "locations") or {}).get("locations") or [] if one.get("active", True)]
        if len(places) < 2:
            return []
        people = self.env["gusto.person"].sudo().search([
            ("company_id", "=", company.id), ("employee_id", "in", self.sudo().line_ids.employee_id.ids), ("hourly", "=", True)])
        at = lambda person: (company._gusto("employee", "addresses", person.uuid) or {}).get("work_addresses") or []
        return [person.uuid for person in people if len([one for one in at(person) if one.get("active")]) > 1]

    def _gusto_rows(self, there, several_places):
        """Everybody with hours on the sheet, or in Gusto. With "why", if their hours cannot go."""
        on_it = {row["employee_uuid"]: row for row in there.get("employee_compensations") or []}
        people = {person.employee_id.id or person.uuid: person for person in
                  self.env["gusto.person"].sudo().with_context(active_test=False).search([("company_id", "=", self.company_id.id)])}
        hours, found = self._gusto_hours(), []
        for line in self.sudo().line_ids.sorted(lambda one: one.employee_id.name.lower()):
            person = people.pop(line.employee_id.id, None)
            row = person and on_it.pop(person.uuid, None) or {}
            jobs = {one.get("job_uuid") for one in row.get("hourly_compensations") or []}
            mine, there_now = hours[str(line.employee_id.id)], self._gusto_there(row)
            why, salary = None, bool(person and person.active and person.jobs and not person.hourly)
            if not person:
                why = _("Not matched to anybody in Gusto yet")
            elif not person.active:
                why = _("Not in Gusto any more")
            elif salary:
                why = _("On a salary there. Check if overtime is paid on top") if any(mine[1:]) else _("On a salary there, so without hours")
            elif not person.jobs:
                why = _("Has no job there yet")
            elif person.uuid in several_places:
                why = _("Works at more than one place there")
            elif not jobs or row.get("excluded"):
                why = _("Left there, and is not on this payroll") if person.left else _("Not on this payroll there")
            elif len(jobs) != 1:
                why = _("Has more than one job there, so only you know which hours belong where")
            by_hand = [_("%(hours)s h %(kind)s", hours=number(minutes / 60), kind=kind) for kind, minutes in (line.kinds or {}).items()]
            if self.rule == "california" and line.premiums:
                by_hand.append(_("%s days with a missed or late meal break", line.premiums))
            if why and not any(mine) and any(there_now) and not salary:  # nothing to enter, but something to take out
                why = _("Has %s h there, but none on this pay sheet", number(sum(there_now)))
            if any(mine) or any(there_now) or by_hand:  # with no hours any more, a zero has to replace the ones that went before
                found.append({
                    "employee": line.employee_id.id, "person": person and person.id, "uuid": person and person.uuid, "name": line.employee_id.name,
                    "hours": mine, "there": there_now, "why": why, "salary": salary, "by_hand": by_hand, "version": row.get("version"),
                    "left": bool(person and person.left),
                    "job": next(iter(jobs)) if len(jobs) == 1 else None, "kinds": [one.get("name") for one in row.get("hourly_compensations") or []]})
        for person in people.values():
            if any(hours_there := self._gusto_there(on_it.get(person.uuid) or {})) and person.hourly:
                found.append({"employee": False, "person": person.id, "uuid": person.uuid, "name": person.name, "hours": [0, 0, 0], "there": hours_there,
                              "why": _("Has %s h there, but is not on this pay sheet", number(sum(hours_there))), "salary": False, "by_hand": []})
        return found

    @api.model
    def _gusto_there(self, row):
        """[regular, overtime, double time] that somebody has in Gusto."""
        some = row.get("hourly_compensations") or []
        return [round(sum(float(one.get("hours") or 0) for one in some if one.get("name") == kind), 2) for kind in KINDS]
