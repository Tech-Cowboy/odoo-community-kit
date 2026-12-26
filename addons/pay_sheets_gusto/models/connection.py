"""Connecting Gusto, once. An administrator does it, and signs in on Gusto's own page: nobody types a password into Odoo."""
import logging

from odoo import _, api, fields, models
from odoo.exceptions import RedirectWarning, UserError

from .tool import NO_ANSWER, GustoError, Tool, installed, practice

_logger = logging.getLogger(__name__)
REAL = "gusto"


class ResCompany(models.Model):
    _inherit = "res.company"

    # Which account it is, and whether that was the real Gusto or the practice payroll. The sign-in itself is not in the database.
    gusto_name = fields.Char("Connected to", readonly=True, copy=False, groups="base.group_system")
    gusto_where = fields.Char(readonly=True, copy=False, groups="base.group_system")

    def _gusto_connected(self):
        """Not after switching between practice and real, and not in a copy of the database: the sign-in is not in there."""
        company = self.sudo()
        return bool(company.gusto_name and company.gusto_where == (practice() or REAL) and Tool(company).signed_in())

    def _gusto_to_connect(self):
        """Nothing if Gusto is connected. If not, the window to do it, or for everybody else the word that an administrator has to."""
        if self._gusto_connected():
            return None
        if self.env.user._is_system():
            return self.env["gusto.connection"].with_company(self).action_open()
        raise UserError(_("Gusto is not connected yet. An administrator does that under Pay Sheets, Gusto, Connection."))

    def _gusto(self, *words):
        """Ask Gusto. If it says no, the person who clicked gets to know why."""
        try:
            return Tool(self).run(*words)
        except GustoError as error:
            raise self._gusto_says_no(error, sending="update" in words) from error

    def _gusto_says_no(self, error, sending):
        if error.sign_in and self.env.user._is_system():
            warning = RedirectWarning(_("Gusto wants you to sign in again."), self.env.ref("pay_sheets_gusto.action_sign_in").id, _("Sign in"))
            warning.loglevel = logging.INFO  # an everyday thing. Without this, Odoo's log shows it like a crash
            return warning
        if error.sign_in:
            return UserError(_("Gusto wants somebody to sign in again. An administrator does that under Pay Sheets, Gusto, Connection."))
        if error.code == "changed_there":
            return UserError(_("Somebody changed this payroll in Gusto in the meantime, so nothing was sent. "
                               "Close this and press Send to Gusto once more."))
        if error.code in NO_ANSWER:
            _logger.info("Gusto did not answer: %s", error)
            if sending:  # they may have arrived before it went silent
                return UserError(_("Gusto did not answer, so the hours may be there or not. Close this and press Send to Gusto once more: "
                                   "it shows what is in the draft now."))
            return UserError(_("Nothing was sent, because Gusto does not answer right now. Please try again in a minute."))
        return UserError(_("Nothing was sent. The answer was: %s", error))


class GustoConnection(models.TransientModel):
    _name = "gusto.connection"
    _description = "Connection to Gusto"

    company_id = fields.Many2one("res.company", required=True, readonly=True, default=lambda self: self.env.company)
    step = fields.Selection([("missing", "No tool"), ("sign_in", "Sign in"), ("connected", "Connected")], compute="_compute_step")
    connected_to = fields.Char(related="company_id.gusto_name")
    practice = fields.Char(compute="_compute_step")
    page = fields.Char("Page to sign in", readonly=True)
    address = fields.Char("The address of the page that did not open")

    @api.depends("company_id")
    def _compute_step(self):
        for one in self:
            one.practice = practice()
            one.step = "missing" if not installed() else "connected" if one.company_id._gusto_connected() else "sign_in"

    @api.model
    def action_open(self, again=False):
        """The window behind the menu. It gets the page to sign in right away, so that everything to do is on one screen."""
        one = self.create({})
        if one.step == "sign_in" or again:
            try:
                one.page = Tool(one.company_id).sign_in_start()
            except GustoError as error:
                raise UserError(_("Gusto did not answer. It said: %s", error)) from error
        return {"type": "ir.actions.act_window", "name": _("Connect Gusto"), "res_model": self._name, "res_id": one.id, "view_mode": "form", "target": "new"}

    def action_page(self):
        return {"type": "ir.actions.act_url", "url": self.page, "target": "new"}

    def action_finish(self):
        """The address was pasted: hand it to the tool, see whose account it is, and show who is on the payroll there."""
        self.ensure_one()
        tool, company = Tool(self.company_id), self.company_id
        try:
            tool.sign_in_finish(self.address or "")
            there = (tool.run("company", "show") or {}).get("summary") or {}
        except GustoError as error:
            raise UserError(str(error)) from error
        # The answer also has the company's tax number. We take the name and nothing else.
        company.write({"gusto_name": there.get("trade_name") or there.get("name") or _("Gusto"), "gusto_where": practice() or REAL})
        self.address = False
        self.env["gusto.person"]._refresh(company)
        return self.env["ir.actions.act_window"]._for_xml_id("pay_sheets_gusto.action_people")

    def action_again(self):
        return self.action_open(again=True)

    def action_disconnect(self):
        """Forget the sign-in. In Gusto itself nothing changes."""
        self.ensure_one()
        Tool(self.company_id).forget()
        self.company_id.write({"gusto_name": False, "gusto_where": False})
