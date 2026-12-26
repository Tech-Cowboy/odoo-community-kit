"""Money that somebody spent for work, and gets back.

They write it down on their phone, with a photo of the receipt, or how far they drove in their own car. A manager approves or declines it, and
says when it was paid back. Nobody approves their own, whatever rights they have. If you do your books in Odoo, take Odoo's own Expenses app
instead: that one knows accounts, taxes and several currencies, and this one doesn't."""
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import format_date, formatLang
from odoo.tools.mimetypes import guess_mimetype

FILES = ("image/jpeg", "image/png", "image/webp", "image/gif", "application/pdf")
THEIRS = {"name", "date", "kind", "price", "distance", "receipt", "note"}  # what people write down themselves
BACK = {"paid": "approved", "approved": "asked", "declined": "asked"}  # where "Undo" leads
MILE = 1.609344  # kilometers


class StaffCost(models.Model):
    _name = "staff.cost"
    _inherit = "staff.own"
    _description = "Expense"
    _order = "date desc, id desc"

    employee_id = fields.Many2one(default=lambda self: self.env.user.employee_id, readonly=True)
    name = fields.Char("What for", required=True)
    date = fields.Date("Day", required=True, default=fields.Date.context_today)
    kind = fields.Selection([("bought", "I bought something"), ("drove", "I drove my own car")], default="bought", required=True)
    price = fields.Monetary("How much")
    distance = fields.Float("How far", digits=(8, 1))
    unit = fields.Selection([("mile", "miles"), ("km", "kilometers")], readonly=True, required=True, default=lambda self: self.env.company.cost_unit)
    rate = fields.Float("For each", digits=(8, 3), readonly=True, default=lambda self: self.env.company.cost_rate)
    rate_text = fields.Char(compute="_compute_rate_text")
    amount = fields.Monetary(compute="_compute_amount", store=True)
    to_pay = fields.Monetary("To pay back", compute="_compute_to_pay", store=True, help="Nothing before it is approved, and nothing once it is paid.")
    currency_id = fields.Many2one("res.currency", required=True, readonly=True, default=lambda self: self.env.company.currency_id)
    receipt = fields.Binary("Receipt")
    note = fields.Text()
    state = fields.Selection([("draft", "Not sent yet"), ("asked", "To approve"), ("approved", "To pay back"), ("paid", "Paid back"), ("declined", "Declined")],
                             default="draft", required=True, readonly=True, copy=False)
    status = fields.Char(compute="_compute_status", help="The state in plain words, as it looks from the reader's side.")
    can_edit = fields.Boolean(compute="_compute_can_edit")
    not_linked = fields.Char(compute="_compute_not_linked")
    answer = fields.Text("Answer", copy=False)
    answered_by_id = fields.Many2one("res.users", "Answered by", readonly=True, copy=False)
    answered_on = fields.Date(readonly=True, copy=False)
    paid_on = fields.Date("Paid back on", readonly=True, copy=False)
    times_sent = fields.Integer(readonly=True, copy=False, help="So that nobody approves something else than what was on the page: see _in_state.")

    _positive = models.Constraint("CHECK (price >= 0 AND distance >= 0)", "Less than nothing can't be paid back.")

    @api.depends("kind", "price", "distance", "rate")
    def _compute_amount(self):
        for cost in self:
            cost.amount = cost.distance * cost.rate if cost.kind == "drove" else cost.price

    @api.depends("state", "amount")
    def _compute_to_pay(self):
        for cost in self:
            cost.to_pay = cost.amount if cost.state == "approved" else 0

    @api.depends("rate", "currency_id")
    def _compute_rate_text(self):
        for cost in self:
            sign, number = cost.currency_id.symbol, formatLang(self.env, cost.rate, digits=2 if round(cost.rate, 2) == cost.rate else 3)
            cost.rate_text = _("at %s each", f"{sign}{number}" if cost.currency_id.position == "before" else f"{number} {sign}")

    @api.depends("state", "mine")
    @api.depends_context("uid")
    def _compute_status(self):
        words = dict(self._fields["state"]._description_selection(self.env))
        for cost in self:
            cost.status = {"asked": _("Sent"), "approved": _("Approved, you get it back")}.get(cost.state, words[cost.state]) if cost.mine else words[cost.state]

    @api.depends("state", "mine")
    @api.depends_context("uid")
    def _compute_can_edit(self):
        for cost in self:
            cost.can_edit = cost.mine and cost.state in ("draft", "declined")

    @api.depends("employee_id")
    @api.depends_context("uid", "allowed_company_ids")
    def _compute_not_linked(self):
        for cost in self:
            cost.not_linked = not cost.employee_id and self._not_linked()

    @api.model
    def _not_linked(self):
        """Why somebody can't write down anything here."""
        there = self.env["hr.employee"].sudo().search([("user_id", "=", self.env.uid)]).company_id  # user.employee_ids only has those of the companies on the screen
        return _("You work for %s. Please choose that company at the top of the page first.", ", ".join(there.mapped("name"))) if there else \
            _("Your login isn't linked to an employee yet. Please ask a manager to do that first.")

    @api.constrains("receipt")
    def _check_receipt(self):
        for cost in self:
            if cost.receipt and guess_mimetype(cost.receipt.content) not in FILES:  # what it is, not what its name says
                raise UserError(_("The receipt has to be a photo or a PDF."))

    # ------------------------------------------------------------ who writes what
    @api.model_create_multi
    def create(self, vals_list):
        """Everybody writes down their own. The rest is decided by the settings and the buttons, whatever was sent along."""
        if self.env.su:
            return super().create(vals_list)
        me, company = self.env.user.employee_id, self.env.company
        if not me:
            raise UserError(self._not_linked())
        given = {"employee_id": me.id, "state": "draft", "rate": company.cost_rate, "unit": company.cost_unit, "currency_id": company.currency_id.id,
                 "answer": False, "answered_by_id": False, "answered_on": False, "paid_on": False, "times_sent": 0}
        return super().create([{**vals, **given} for vals in vals_list])

    def _may_change(self):
        return THEIRS if not self or self.mine else {"answer"}

    def write(self, vals):
        """ir.access.csv says which expenses somebody may change and until when, this says which part of them."""
        if not self.env.su and any(set(vals) - cost._may_change() for cost in self):
            raise AccessError(_("Use the buttons for that."))
        return super().write(vals)

    # ------------------------------------------------------------ the buttons
    def _only_managers(self):
        """Also not by giving one's own employee record another login for a moment."""
        super()._only_managers()
        if any(cost.create_uid == self.env.user for cost in self):
            raise AccessError(_("This one is about you. Somebody else has to do that."))

    def _in_state(self, state):
        """The page sends along how often each of these had been sent when it was loaded: one number, or one for each line of a list. More by now
        means that it was taken back, changed and sent again in the meantime."""
        if any(cost.state != state for cost in self):
            raise UserError(_("Somebody was faster. Please reload the page."))
        seen = self.env.context.get("seen_times_sent")
        for cost in self:
            before = seen.get(str(cost.id)) if isinstance(seen, dict) else seen
            if before is not None and before != cost.times_sent:
                raise UserError(_("“%s” was changed and sent again while you had this page open. Please reload it and look once more.", cost.name))

    def action_send(self):
        for cost in self:
            if not cost.can_edit:
                raise UserError(_("This can't be sent any more."))
            if cost.kind == "drove" and not cost.rate:
                cost._take_rate()
            if not cost.amount:
                raise UserError(_("How far was it?") if cost.kind == "drove" else _("How much was it?"))
            if cost.kind == "bought" and not cost.receipt and not (cost.note or "").strip():
                raise UserError(_("The receipt is missing. Add a photo of it, or write in the note why there isn't one."))
            cost.sudo().write({"state": "asked", "answer": False, "answered_by_id": False, "answered_on": False, "times_sent": cost.times_sent + 1})
            cost._tell(cost._managers(), "_say_sent")

    def _take_rate(self):
        """The rate was set after this was written down, and maybe for kilometers instead of miles. Then it is the same way in the other unit."""
        company, far = self.sudo().employee_id.company_id, self.distance
        if not company.cost_rate:
            raise UserError(_("There is no rate for each mile or kilometer yet. Please ask a manager to set one."))
        if company.cost_unit != self.unit:
            far = far * MILE if self.unit == "mile" else far / MILE
        self.sudo().write({"rate": company.cost_rate, "unit": company.cost_unit, "distance": far})

    def action_take_back(self):
        """Back to a draft, while it still waits for an answer."""
        if not all(cost.mine for cost in self):
            raise AccessError(_("Only they can take it back."))
        self._in_state("asked")
        self.sudo().state = "draft"

    def action_approve(self):
        self._answer("approved", "_say_approved")

    def action_decline(self):
        if any(not (cost.answer or "").strip() for cost in self):
            raise UserError(_("Say in a few words why, under “Your answer”. They get to read it."))
        self._answer("declined", "_say_declined")

    def _answer(self, state, say):
        self._only_managers()
        self._in_state("asked")
        self.sudo().write({"state": state, "answered_by_id": self.env.uid, "answered_on": fields.Date.context_today(self)})
        for cost in self:
            cost._tell(cost.sudo().employee_id.user_id, say)

    def action_paid(self):
        self._only_managers()
        self._in_state("approved")
        self.sudo().write({"state": "paid", "paid_on": fields.Date.context_today(self)})

    def action_undo(self):
        """One step back, for when a manager pressed the wrong button."""
        self._only_managers()
        for cost in self.filtered(lambda one: one.state in BACK):
            cost.sudo().write({"state": BACK[cost.state], "paid_on": False})

    # ------------------------------------------------------------ the messages
    def _in_words(self):
        return _("%(what)s, %(amount)s, on %(day)s", what=self.name, amount=self.currency_id.format(self.amount), day=format_date(self.env, self.date, date_format="MMMM d"))

    def _say_sent(self):
        return _("%s spent money for work", self.employee_id.name), _("%s. Please have a look.", self._in_words()), _("Look at it")

    def _say_approved(self):
        return _("Your expense is approved"), _("%s. You get it back.", self._in_words()), _("Open it")

    def _say_declined(self):
        return _("Your expense was declined"), _("%s. Open it to read why. You can change it and send it again.", self._in_words()), _("Read why")
