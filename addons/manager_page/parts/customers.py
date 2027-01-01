"""New leads and late follow-ups, from Odoo's CRM."""
from datetime import timedelta

from odoo import _, models
from odoo.fields import Domain
from odoo.tools.mail import html_to_inner_content

SELLERS = "sales_team.group_sale_salesman"
MOVES = ("team_id", "stage_id", "company_id")  # what Odoo may change on a lead when somebody gets it


class Leads(models.AbstractModel):
    _name = "manager.part.leads"
    _inherit = "manager.part"
    _description = "Leads that nobody has"
    _waits_in, _area, _urgent, _icon, _first = "crm.lead", "manager_page.area_customers", 10, "person_add", "create_date, id"

    def _title(self):
        return _("Leads that nobody has")

    def _waiting(self):
        return [("user_id", "=", False), ("won_status", "=", "pending")]

    def _row(self, lead):
        who, since = lead.contact_name or lead.partner_name, self._day_of(lead.create_date)
        words, waits = html_to_inner_content(lead.description or ""), _("Waits since %s", self._day(since))
        row = {"title": who or lead.name, "day": str(since), "quote": words[:160] + ("..." if len(words) > 160 else ""),
               "text": ". ".join(filter(None, [who and lead.name, lead.phone or lead.email_from]))}
        if lead.expected_revenue:
            row["side"] = lead.company_currency.format(lead.expected_revenue)
        return {**row, "late": waits} if since < self._today() - timedelta(days=1) else {**row, "chips": [waits]}

    def _buttons(self, lead):
        return [{"name": "give", "label": _("Give to somebody"), "ask": "who", "head": _("Who calls them?"), "help": lead.name, "many": _("Given to %(who)s: %(count)s leads.")},
                {"name": "take", "label": _("I'll take it"), "many": _("Yours now: %(count)s leads.")}]

    def _people(self, lead):
        return self._users(SELLERS, self._busy if self.env.user.has_group("sales_team.group_sale_salesman_all_leads") else None, lead.company_id)

    def _busy(self, users):
        """How many each of them has. Only for somebody who may see all of them, or the number would be wrong."""
        found = self.env["crm.lead"]._read_group([("user_id", "in", users.ids), ("won_status", "=", "pending")], ["user_id"], ["__count"])
        return {user: _("1 lead") if count == 1 else _("%s leads", count) for user, count in found}

    def _do_give(self, lead, user):
        name, before = lead.name, {field: lead[field].id for field in MOVES}
        before["followers"] = self._hand_over(lead, {"user_id": user})
        return _("%(who)s has it now: %(what)s.", who=self.env["res.users"].browse(user).name, what=name), before

    def _undo_give(self, lead, before):
        user = lead.user_id
        lead.write({"user_id": False, **{field: before[field] for field in MOVES}})
        return self._off_again(lead, user, before["followers"])

    def _do_take(self, lead, given):
        return _("It's yours now: %s.", lead.name), self._do_give(lead, self.env.uid)[1]

    def _undo_take(self, lead, before):
        return self._undo_give(lead, before)

    def _now(self, lead):
        return _("%s has it now", lead.user_id.name) if lead.user_id else ""


class FollowUps(models.AbstractModel):
    """A follow-up is one of Odoo's activities on a lead: call back, send the offer, ..."""

    _name = "manager.part.follow_ups"
    _inherit = "manager.part"
    _description = "Follow-ups that are late"
    _waits_in, _area, _urgent, _icon, _first = "mail.activity", "manager_page.area_customers", 20, "phone", "date_deadline, id"

    def _title(self):
        return _("Follow-ups that are late")

    def _there(self):
        """Odoo always has activities, but only the CRM has leads."""
        return "crm.lead" in self.env

    def _may(self):
        return self._has("crm.lead", "write") and super()._may()

    def _waiting(self):
        return [("res_model", "=", "crm.lead"), ("date_deadline", "<", self._today())]

    def _answerable(self):
        """Odoo can't search activities by who may change them. With leads that's fine: whoever may see one may change it."""
        return Domain(self._waiting())

    def _row(self, step):
        return {"title": step.summary or step.activity_type_id.name, "day": str(step.date_deadline), "late": self._late(step.date_deadline),
                "text": _("%(lead)s. %(who)s has it", lead=step.res_name, who=step.user_id.name) if step.user_id else step.res_name}

    def _open(self, step):
        return step.res_model, step.res_id

    def _buttons(self, step):
        return [{"name": "tomorrow", "label": _("Tomorrow"), "many": _("Moved to tomorrow: %(count)s.")},
                {"name": "done", "label": _("Done"), "ask": "why", "head": _("What came of it?"), "send": _("It's done"),
                 "help": _("It goes into the history of %s. You don't have to write anything.", step.res_name)}]

    def _do_tomorrow(self, step, given):
        before = step.date_deadline
        step.action_reschedule_tomorrow()
        return _("Moved to tomorrow: %s.", step.summary or step.activity_type_id.name), before

    def _undo_tomorrow(self, step, before):
        step.date_deadline = before

    def _do_done(self, step, words):
        """No Undo: it is in the history of the lead."""
        lead = step.res_name
        step.action_feedback(feedback=words or False)
        return _("Done. It's in the history of %s.", lead)

    def _now(self, step):
        return _("Done") if step.date_done else _("Moved to %s", self._day(step.date_deadline))
