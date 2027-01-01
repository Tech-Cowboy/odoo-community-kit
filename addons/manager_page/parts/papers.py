"""Expenses and papers to sign, from the packages Staff Expenses and Staff Papers."""
from datetime import timedelta

from odoo import _, models

QUIET = 3  # days that somebody has for signing before it shows up here, and again after each reminder


class Expenses(models.AbstractModel):
    _name = "manager.part.expenses"
    _inherit = "manager.part"
    _description = "Expenses to approve"
    _waits_in, _urgent, _icon, _first = "staff.cost", 30, "receipt_long", "date, id"

    def _title(self):
        return _("Expenses to approve")

    def _may(self):
        return super()._may() and self.env.user.has_group("hr.group_hr_user")

    def _waiting(self):
        return [("state", "=", "asked"), ("employee_id.user_id", "!=", self.env.uid), ("create_uid", "!=", self.env.uid)]

    def _row(self, cost):
        return {"title": cost.employee_id.name, "face": self._face(cost.employee_id), "side": cost.currency_id.format(cost.amount),
                "text": _("%(what)s, %(day)s", what=cost.name, day=self._day(cost.date)), "quote": cost.note or "", "chips": self._proof(cost)}

    def _proof(self, cost):
        if cost.kind == "drove":
            unit = dict(cost._fields["unit"]._description_selection(self.env))[cost.unit]
            return [_("Own car, %(far)s %(unit)s", far=f"{cost.distance:g}", unit=unit)]
        return [] if cost.receipt else [_("Without a receipt")]

    def _buttons(self, cost):
        return [{"name": "approve", "label": _("Approve"), "many": _("Expenses approved: %(count)s.")},
                {"name": "decline", "label": _("Decline"), "ask": "why", "must": True, "head": _("Decline it?"),
                 "help": _("%s reads your words, and can change it and send it again.", cost.employee_id.name)}]

    def _do_approve(self, cost, given):
        cost.action_approve()
        return _("Approved. %(who)s gets %(amount)s back.", who=cost.employee_id.name, amount=cost.currency_id.format(cost.amount)), True

    def _undo_approve(self, cost, before):
        """They have a message already that they get it back. So they hear about this as well, before they count on the money."""
        cost.action_undo()
        who = cost.employee_id.user_id
        if not who.active:
            return None
        self.env["mail.thread"].message_notify(
            model=cost._name, res_id=cost.id, partner_ids=who.partner_id.ids, subject=_("Not approved yet after all: %s", cost.name),
            body=_("“%(what)s”, %(amount)s, isn't approved yet after all. Please wait for a new answer before you count on the money.",
                   what=cost.name, amount=cost.currency_id.format(cost.amount)))
        return _("It waits again, and %s got a message about it.", cost.employee_id.name)

    def _do_decline(self, cost, why):
        """No Undo: the message is out."""
        cost.answer = why
        cost.action_decline()
        return _("Declined. %s got a message.", cost.employee_id.name)


class Papers(models.AbstractModel):
    _name = "manager.part.papers"
    _inherit = "manager.part"
    _description = "Papers that aren't signed"
    _waits_in, _urgent, _icon = "staff.paper", 40, "contract"

    def _title(self):
        return _("Papers that aren't signed")

    def _last_by(self, paper):
        """Who reminded them, or signed last. Whoever signs in the meantime doesn't stop a reminder, so this isn't in _with_it."""
        return max(paper.sign_ids, key=lambda sign: sign.write_date).write_uid if paper.sign_ids else super()._last_by(paper)

    def _late_signs(self):
        """Who had some days for it, and has a login to sign with. Nobody is reminded of their own paper by themselves."""
        return [("state", "=", "open"), ("employee_id.active", "=", True), ("employee_id.user_id", "not in", (False, self.env.uid)),
                "|", ("reminded_on", "=", False), ("reminded_on", "<=", self._today() - timedelta(days=QUIET))]

    def _waiting(self):
        return [("sign_ids", "any", self._late_signs())]

    def _rows(self, papers):
        late = self.env["staff.paper.sign"].search([("paper_id", "in", papers.ids), *self._late_signs()])
        return [self._row(paper, late.filtered(lambda sign: sign.paper_id == paper)) for paper in papers]

    def _row(self, paper, late):
        names = sorted(late.employee_id.mapped("name"))
        text = _("Still missing: %s", ", ".join(names[:3])) + (_(" and %s more", len(names) - 3) if len(names) > 3 else "")
        return {"title": paper.display_name, "text": text, "chips": [_("%(signed)s of %(asked)s signed", signed=paper.signed, asked=paper.asked)]}

    def _buttons(self, paper):
        return [{"name": "remind", "label": _("Remind them")}]

    def _do_remind(self, paper, given):
        """The app sends everybody one reminder a day at most, however often somebody presses."""
        return paper.action_remind()["params"]["message"]
