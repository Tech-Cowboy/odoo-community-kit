"""The window before anything is sent, and the sending."""
import csv
import logging
import tempfile

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_date

from .pay_sheet import KINDS, number
from .tool import GustoError, Tool, practice

_logger = logging.getLogger(__name__)


class GustoSend(models.TransientModel):
    _name = "gusto.send"
    _description = "Hours to Gusto"

    sheet_id = fields.Many2one("pay.sheet", required=True, readonly=True, ondelete="cascade")
    payroll = fields.Char(required=True, readonly=True)  # Gusto's number of the draft
    payday = fields.Date(readonly=True)
    rows = fields.Json(readonly=True)  # see pay.sheet._gusto_rows
    everybody = fields.Json(readonly=True)  # what the sheet said when this was opened, see pay.sheet._gusto_everybody
    going = fields.Integer(compute="_compute_table")
    unmatched = fields.Integer(compute="_compute_table")
    table = fields.Html(compute="_compute_table", sanitize=False)

    @api.depends("rows")
    @api.depends_context("lang")
    def _compute_table(self):
        day = lambda date: format_date(self.env, date, date_format="MMM d")
        for one in self:
            going = one._going()
            one.going, one.unmatched = len(going), len([row for row in one.rows or [] if row["employee"] and not row["person"]])
            one.table = self.env["ir.qweb"]._render("pay_sheets_gusto.table", {
                "going": going, "sums": [sum(row["hours"][kind] for row in going) for kind in range(3)], "todo": one._todo(), "practice": practice(),
                "replaces": any(any(row["there"]) for row in going), "same": going and all(row["there"] == row["hours"] for row in going),
                "salary": ", ".join(row["name"] for row in one.rows or [] if row["salary"]), "left": ", ".join(row["name"] for row in going if row["left"]),
                "first": day(one.sheet_id.first), "last": day(one.sheet_id.last), "payday": one.payday and day(one.payday)})

    def _going(self):
        return [row for row in self.rows or [] if not row["why"]]

    def _todo(self):
        """[[name, what]] that somebody has to do in Gusto: hours that cannot go from here, time off, meal breaks."""
        found = []
        for row in self.rows or []:
            # A salary covers the regular hours. Some people are owed overtime on top of it, and only a person can tell who.
            hours = [0, *row["hours"][1:]] if row["salary"] else row["hours"]
            left = any(hours) and row["why"] and row["employee"]
            what = ", ".join(filter(None, [self._words(hours) if left else None, *row["by_hand"]]))
            why = row["why"] if left or not row["salary"] else None
            if what or why:
                found.append([row["name"], ". ".join(filter(None, [what, why]))])
        return found

    @api.model
    def _words(self, hours):
        kinds = (_("%s h", number(hours[0])), _("%s h overtime", number(hours[1])), _("%s h double time", number(hours[2])))
        return ", ".join(words for words, some in zip(kinds, hours) if some) or _("nothing")

    def action_people(self):
        return self.env["ir.actions.act_window"]._for_xml_id("pay_sheets_gusto.action_people")

    def action_send(self):
        """Write the hours into the draft. Nothing else changes there, and nobody gets paid."""
        self.ensure_one()
        sheet, going = self.sheet_id, self._going()
        sheet.sudo().lock_for_update()
        sheet._gusto_check()
        people = {person.employee_id.id: person.uuid for person in self.env["gusto.person"].sudo().browse(row["person"] for row in going)}
        if self.everybody != sheet._gusto_everybody() or any(people.get(row["employee"]) != row["uuid"] for row in going):
            raise UserError(_("Something changed since this window was opened. Close it and press Send to Gusto once more."))
        if not going:
            raise UserError(_("There is nobody whose hours can go."))
        tool = Tool(sheet.company_id)
        with tempfile.NamedTemporaryFile("w", suffix=".csv", newline="") as file:
            self._write_csv(file, going)
            sheet.company_id._gusto("payroll", "update", self.payroll, "--input", file.name, "--confirm")
        # From here on it has happened. So nothing below may fail, or the sheet would not know about it.
        todo = self._todo()
        try:
            draft = tool.run("payroll", "prepare", self.payroll, "--confirm") or {}
            rows = {row["employee_uuid"]: row for row in draft.get("employee_compensations") or []}
            for row in going:
                there, sent = sheet._gusto_there(rows.get(row["uuid"]) or {}), row["hours"]
                if there != sent:
                    todo.append([row["name"], _("Please check: Gusto shows %(there)s, and we sent %(sent)s", there=self._words(there), sent=self._words(sent))])
        except GustoError as error:
            _logger.warning("Gusto: the hours went, but could not be read back: %s", error)
            todo.append([_("Everybody"), _("The hours went, but Gusto could not be asked whether they arrived. Please look there")])
        sheet.sudo().write({
            "gusto_sent": self.everybody, "gusto_sent_on": fields.Datetime.now(), "gusto_sent_by_id": self.env.uid, "gusto_where": practice(),
            "gusto_todo": todo})
        return {"type": "ir.actions.act_window_close"}

    @api.model
    def _write_csv(self, file, going):
        """The way the tool wants it. "version" tells Gusto what we looked at, so it refuses if somebody changed it since. An empty cell leaves
        alone what is there, a zero replaces it. A zero for a kind of pay that somebody does not have would be refused, so that stays empty."""
        rows = csv.writer(file)
        rows.writerow(["employee_uuid", "version", "job_uuid", "regular_hours", "overtime_hours", "double_overtime_hours"])
        for row in going:
            hours = [f"{some:.2f}" if some or kind in row["kinds"] else "" for kind, some in zip(KINDS, row["hours"])]
            rows.writerow([row["uuid"], row["version"] or "", row["job"], *hours])
        file.flush()
