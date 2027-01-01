from odoo import Command
from odoo.tests import tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestRules(Nursery):
    """Somebody has rules in Odoo that write to customers. They are for new leads, not for those that are only brought over.

    This needs Odoo's own module base_automation next to ours."""

    def setUp(self):
        super().setUp()
        if "base.automation" not in self.env:
            self.skipTest("Odoo's automation rules are not installed")
        self.addCleanup(self.env["base.automation"]._unregister_hook)
        self.long_ago = {name: "2024-03-02T10:00:00.000Z" for name in ("createdAt", "lastStatusChangeAt", "updatedAt")}
        self.thanks = self.rule("Thank-you email", "on_create", name="Thank you {{ object.name }}")

    def rule(self, title, trigger, name="Hello", **more):
        model = self.env["ir.model"]._get("crm.lead")
        letter = self.env["mail.template"].create({
            "name": title, "model_id": model.id, "subject": name, "body_html": "<p>Hello</p>", "email_to": "{{ object.email_from }}"})
        return self.env["base.automation"].create({
            "name": title, "model_id": model.id, "trigger": trigger, **more,
            "action_server_ids": [Command.create({
                "name": title, "model_id": model.id, "state": "mail_post", "template_id": letter.id})]})

    def counter(self, title, trigger="on_create_or_write", code="", **more):
        """A rule with a few lines of code, which leave a trace each time."""
        model = self.env["ir.model"]._get("crm.lead")
        self.env["base.automation"].create({"name": title, "model_id": model.id, "trigger": trigger, **more, "action_server_ids": [Command.create({
            "name": title, "model_id": model.id, "state": "code",
            "code": code or f"env['res.partner.category'].create({{'name': '{title} ' + record.name}})"})]})

    def ran(self, title):
        return self.env["res.partner.category"].search_count([("name", "like", title)])

    def letters(self):
        return self.env["mail.mail"].sudo().search([("model", "=", "crm.lead")]).mapped("subject")

    def test_old_customers_get_nothing(self):
        self.rule("Any change", "on_create_or_write")
        self.rule("Congratulations", "on_stage_set", trg_field_ref=self.env.ref("crm.stage_lead4").id)
        self.rule("Won", "on_create_or_write", name="Thank you for your order", filter_domain="[('won_status', '=', 'won')]")
        known = self.leads.create({"name": "June called", "type": "opportunity", "email_from": "june@calder.example"})
        self.env.flush_all()
        before = self.letters()
        for number in range(12):
            self.comes_in(f"Ivy{number} Calder", phone=f"+131255501{number:02}", status="won", createdAt="2024-03-02T10:00:00.000Z")
        code = self.comes_in("June Albrecht", phone="+13125550177", worth=900)
        contact = self.there.opportunities[code]["contactId"]
        self.there.note(contact, "Wants native plants", self.dana_there)
        self.there.task(contact, "Call June", "2027-01-08T15:00:00.000Z", self.dana_there)
        self.start()
        self.assertEqual(self.leads.search_count([("highlevel_id", "!=", False)]), 13)
        self.assertEqual(known.highlevel_id, code)
        self.assertEqual(self.letters(), before, "Nobody gets a message")
        self.look()
        self.assertEqual(self.letters(), before)
        self.there.note(contact, "Called again", self.dana_there)
        self.there.note(self.there.opportunities[self.leads.search([("won_status", "=", "won")], limit=1).highlevel_id]["contactId"], "Sent her a card")
        self.look()
        self.assertEqual(self.letters(), before, "Nor when somebody writes a note at an old one")

    def test_somebody_wins_one_later(self):
        """The same rule, for a lead that is won today. Odoo writes that down in several pieces, and the customer gets one email all the same."""
        there, here = self.comes_in("Ivy Calder"), self.comes_in("Ben Ortiz", phone="")
        self.start()
        won = "[('won_status', '=', 'won')]"
        self.rule("Won", "on_create_or_write", name="Your order {{ object.name }}", filter_domain=won)
        self.counter("Won", filter_domain=won)
        self.there.change(there, status="won")
        self.look()
        self.assertEqual(self.letters(), ["Your order Patio for Ivy Calder"])
        self.assertEqual(self.ran("Won Patio for Ivy"), 1)
        self.lead(here).with_user(self.dana).action_set_won_rainbowman()
        self.env.flush_all()
        self.assertEqual(self.ran("Won Patio for Ben"), 1, "As often as by hand")
        self.look()
        self.look()
        self.assertEqual(len(self.letters()), 2, "And what the bridge writes down for itself is nobody's business")
        self.assertEqual(self.ran("Won"), 2)
        self.comes_in("Nora Finch", phone="", status="won")
        self.look()
        self.assertEqual(len(self.letters()), 4, "One that was won before Odoo saw it: the thank-you for new ones, and one for the order")
        self.assertEqual(self.ran("Won Patio for Nora"), 1)

    def test_one_change_there_is_one_change_here(self):
        code = self.comes_in("Ivy Calder")
        self.start()
        self.counter("Any", code="env.flush_all(); env['res.partner.category'].create({'name': 'Any ' + record.name})")
        step, more = [line["id"] for line in self.yard["stages"]], self.there.contact("Ivy Calder", "ivy@calder.example", "+13125550142", "Calder Farm")
        for number, change in enumerate((
                {"pipelineStageId": step[1]}, {"monetaryValue": 900}, {"status": "lost", "lostReasonId": self.price}, {"status": "open"},
                {"status": "abandoned"}, {"status": "won"}, {"status": "lost"}, {"status": "won"}, {"status": "open", "pipelineStageId": step[2]},
                {"assignedTo": self.dana_there}, {"contactId": more}), 1):
            self.there.change(code, **change)
            self.look()
            self.assertEqual(self.ran("Any"), number, change)
            lead = self.lead(code)
            self.assertEqual(lead._highlevel_status(), self.there.opportunities[code]["status"])
            self.assertEqual(lead.active, lead._highlevel_status() in ("open", "won"))
            self.assertEqual(lead.highlevel_line, "In step with GoHighLevel")
        self.assertTrue(0 < lead.probability < 100, "Open again, and Odoo works out how likely it is")
        self.there.change(code, assignedTo=self.sam_there)  # he has no login here
        self.look()
        self.there.change(code, assignedTo="")
        self.there.note(self.there.opportunities[code]["contactId"], "Wants native plants", self.dana_there)
        self.look()
        self.assertEqual(self.ran("Any"), number + 1, "Dana doesn't have it any more. Who has it there instead is no change at the lead")
        del self.there.opportunities[code]
        self.older()
        before = self.ran("Any")
        self.look()
        self.assertFalse(lead.active)
        self.assertEqual(self.ran("Any"), before + 1)

    def test_closed_ones_that_come_with_a_later_start(self):
        """First only the open ones, later the closed ones too. They are just as old then."""
        for number in range(5):
            self.comes_in(f"Ivy{number} Calder", phone="", status="won", **self.long_ago)
        self.rule("Won", "on_create_or_write", name="Your order", filter_domain="[('won_status', '=', 'won')]")
        self.start(closed=False)
        self.look()
        self.assertFalse(self.leads.search_count([("highlevel_id", "!=", False)]))
        self.accounts.start([self.yard["id"]], True)
        self.look()
        self.assertEqual(self.leads.search_count([("highlevel_id", "!=", False)]), 5)
        self.assertFalse(self.letters())
        self.comes_in("Ben Ortiz", phone="")
        self.look()
        self.assertEqual(self.letters(), ["Thank you Patio for Ben Ortiz"])

    def test_a_pipeline_that_was_away_for_a_while(self):
        """Chosen again, or connected again: what happened there in the meantime is old, for leads that Odoo knows and for those that it doesn't."""
        self.rule("Won", "on_create_or_write", name="Your order", filter_domain="[('won_status', '=', 'won')]")
        known = self.comes_in("Ivy Calder", pipeline=self.shop)
        self.start(self.yard, self.shop)

        def away():
            self.accounts.start([self.yard["id"]])
            self.look()
            self.accounts.start([self.yard["id"], self.shop["id"]])

        def disconnected():
            self.accounts.disconnect()
            self.accounts.connect("made-up-key")
            self.accounts.start([self.yard["id"], self.shop["id"]])

        for number, (gone, status) in enumerate(((away, "won"), (disconnected, "lost")), 1):
            self.there.change(known, status=status)
            self.comes_in(f"Ben{number} Ortiz", phone="", pipeline=self.shop, status="won", **self.long_ago)
            mine = self.env["crm.lead"].with_context(highlevel_brings=True).create(
                {"name": f"Nora{number} called", "type": "opportunity", "email_from": f"nora{number}@calder.example", "contact_name": f"Nora{number} Finch"})
            code = self.comes_in(f"Nora{number} Finch", phone="", pipeline=self.shop)
            gone()
            seen = self.accounts.preview([self.yard["id"], self.shop["id"]])
            self.look()
            self.assertEqual(self.lead(known)._highlevel_status(), status)
            self.assertEqual(self.leads.search_count([("contact_name", "=", f"Ben{number} Ortiz")]), 1)
            self.assertEqual(mine.highlevel_id, code, "And whoever is here already is linked once more, as the preview says")
            self.assertEqual(len(seen["joined"]), 1)
            self.assertFalse(self.letters())
        self.comes_in("Ben Later", phone="", pipeline=self.shop)
        self.look()
        self.assertEqual(self.letters(), ["Thank you Patio for Ben Later"])

    def test_what_a_rule_sets_goes_there(self):
        self.start()
        self.counter("Dana takes new ones", "on_create", f"record.write({{'user_id': {self.dana.id}, 'expected_revenue': 750}})")
        self.counter("A won one is hers", filter_domain="[('won_status', '=', 'won')]", code="record.write({'name': 'Won by Dana'})")
        code = self.comes_in("Ivy Calder", worth=0)
        self.look()
        self.look()
        it = self.there.opportunities[code]
        self.assertEqual((it["assignedTo"], it["monetaryValue"]), (self.dana_there, 750))
        self.assertEqual(self.lead(code).highlevel_line, "In step with GoHighLevel")
        self.there.change(code, status="won", name="Patio and pond")
        self.look()
        self.look()
        self.assertEqual((it["status"], it["name"], self.lead(code).name), ("won", "Won by Dana", "Won by Dana"))

    def test_whoever_comes_in_later_does(self):
        self.start()
        self.comes_in("Ivy Calder")
        self.look()
        self.assertEqual(self.letters(), ["Thank you Patio for Ivy Calder"], "The rule is for new leads, and this is one")
        self.env["crm.lead"].create({"name": "By hand", "email_from": "ben@ortiz.example"})
        self.env.flush_all()
        self.assertIn("Thank you By hand", self.letters())

    def test_a_first_look_that_is_cut_short(self):
        """It goes on in the next round, and the rules still rest."""
        for number in range(60):
            self.comes_in(f"Ivy{number} Calder", phone=f"+131255501{number:02}")
        self.accounts.connect("made-up-key")
        self.accounts.start([self.yard["id"]])
        self.patch(self.registry["highlevel.account"], "_breathe", self.once_tired())
        self.round()
        self.assertEqual(self.leads.search_count([("highlevel_id", "!=", False)]), 50)
        self.look()
        self.assertEqual(self.leads.search_count([("highlevel_id", "!=", False)]), 60)
        self.assertFalse(self.letters())

    def once_tired(self):
        from ..models.account import Tired
        times = []

        def breathe(_account):
            times.append(1)
            if len(times) == 1:
                raise Tired
        return breathe

    def test_the_preview_names_them(self):
        self.rule("Ask again", "on_time_updated", trg_date_range=3, trg_date_range_type="day")
        self.rule("Switched off", "on_create").active = False
        self.comes_in()
        self.accounts.connect("made-up-key")
        self.assertEqual(self.accounts.preview([self.yard["id"]])["rules"], {"rest": ["Thank-you email"], "clock": ["Ask again"]})
