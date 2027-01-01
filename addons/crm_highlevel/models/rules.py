"""Automation rules in Odoo, and what the bridge writes at leads.

Somebody may have a rule like "send an email when a lead is won". There are three kinds of writing, and only one is for such a rule:
- What changed in GoHighLevel. It is written in one piece with _highlevel_change(), and a rule runs once for it, so a customer gets one email.
- What is old. A lead that was there before its pipeline was chosen is brought over, and nobody wants to thank for an order from last year.
- What the bridge notes down for itself at a lead. That is nobody's business.

Rules that go by the clock can't rest: they find those leads later, by themselves. The preview names both."""
from odoo import api, models

from .values import moment

RESTS = "highlevel_brings"  # in the context: what is written now is old, and only new in Odoo. No rule hears of it, also not one for follow-ups
CHANGE = "highlevel_change"  # in the context: somebody changed this today. It holds which rule ran for which lead
OTHER = ("on_change", "on_unlink", "on_webhook", "on_message_received", "on_message_sent")  # nothing that bringing leads over sets off


class Account(models.Model):
    _inherit = "highlevel.account"

    def _register_hook(self):
        """Automation rules are a module of their own that need not be there, so we can't inherit from it. It is asked for them here instead."""
        super()._register_hook()
        rules = self.env.registry.get("base.automation")
        if rules is None or hasattr(rules._get_actions, "highlevel"):
            return
        found, process = rules._get_actions, rules._process

        def _get_actions(self, records, triggers):
            context = self.env.context
            notes_down = context.get("highlevel_quiet") and records._name == "crm.lead" and CHANGE not in context
            return self.browse() if context.get(RESTS) or notes_down else found(self, records, triggers)

        def _process(self, records, *args, **more):
            """Odoo works out some values by themselves, and asks the rules again for each of them."""
            ran = self.env.context.get(CHANGE)
            if ran is not None and records._name == "crm.lead":
                records = records.filtered(lambda lead: (self.id, lead.id) not in ran and self._check_trigger_fields(lead))
                ran.update((self.id, lead.id) for lead in records)
            return process(self, records, *args, **more)
        _get_actions.highlevel = True
        rules._get_actions, rules._process = _get_actions, _process

    @api.model
    def _brings(self):
        """In this context, the rules rest. Whoever uses it calls flush_all() at the end, because Odoo works out some values only then."""
        return {RESTS: True}

    def _happens(self):
        """In this context, they run, each of them once for a lead."""
        return {CHANGE: set()}

    def _is_old(self, team, since=None):
        """Whether what comes from this pipeline now is only brought over: everything in the first look after it was chosen, and later on a lead
        that was made there before that. Such a one comes when somebody wants the closed leads too, or moves it there from another pipeline."""
        begin = team.highlevel_started or self.started
        return not team.highlevel_filled or bool(since and begin and moment(since) < begin)

    @api.model
    def _rules(self):
        """The names of the rules for leads: those that rest, and those that go by the clock."""
        if "base.automation" not in self.env:
            return {"rest": [], "clock": []}
        rules = self.env["base.automation"].sudo().search([("model_name", "=", "crm.lead"), ("active", "=", True), ("trigger", "not in", OTHER)])
        clock = rules.filtered(lambda rule: rule.trigger.startswith("on_time"))
        return {"rest": (rules - clock).mapped("name"), "clock": clock.mapped("name")}


class Lead(models.Model):
    _inherit = "crm.lead"

    def _highlevel_change(self, values, pipeline):
        """What changed there, in one piece. Odoo works some things out later, and a rule may wait for just those. So that happens in here too.
        Returns whether a rule ran, because then the lead may not be any more what was written."""
        account, team = self.env["highlevel.account"]._the_one(), self.env["crm.team"]._highlevel_chosen().filtered(lambda team: team.highlevel_id == pipeline)
        self.env.flush_all()  # not what is still open from before
        lead = self.with_context(**(account._brings() if account._is_old(team) else account._happens()))
        lead.write(values)
        lead.env.flush_all()
        return bool(lead.env.context.get(CHANGE))
