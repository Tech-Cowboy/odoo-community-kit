from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from .there import DANA, ME, BridgeCase


@tagged("post_install", "-at_install")
class TestLeads(BridgeCase):

    def test_everything_arrives(self):
        tag = self.there.add("crm.tag", name="Lavender")
        number, lead = self.arrive(
            partner_name="Delgado Events", phone="555-0142", description="<p>For a wedding</p>", stage_id=3, tag_ids=[tag], priority="2",
            expected_revenue=380.0, date_deadline="2026-06-12")
        self.assertEqual(
            (lead.name, lead.contact_name, lead.partner_name, lead.email_from),
            ("40 lavender plants", "Rosa Delgado", "Delgado Events", "rosa@delgado.example"))
        self.assertEqual((lead.priority, lead.expected_revenue, str(lead.date_deadline)), ("2", 380.0, "2026-06-12"))
        self.assertEqual(
            (lead.stage_id.name, lead.team_id.name, lead.tag_ids.name, str(lead.description)), ("Site visit", "Website", "Lavender", "<p>For a wedding</p>"))
        self.assertFalse(lead.user_id, "Nobody has it, so nobody gets it, also not whoever runs the queue")
        if "iap_enrich_done" in lead._fields:
            self.assertTrue(lead.iap_enrich_done, "The customer's address isn't sent to a lookup service from here as well")
        # Hearing about the same lead again changes nothing on either side, and makes no second one.
        self.there.calls.clear()
        self.changed(number)
        self.assertFalse([call for call in self.there.calls if call[1] not in ("read", "search_read", "search")])
        self.assertEqual(self.leads.search_count([]), 1)
        self.assertEqual(self.leads._bridge_compare(), 0)

    def test_which_leads_travel(self):
        self.setting("bridge_leads.which", "teams")
        self.setting("bridge_leads.teams", " website , Garden tours")
        self.assertTrue(self.arrive()[1])
        self.assertFalse(self.arrive(team_id=2)[1])
        self.assertFalse(self.arrive(active=False)[1], "What was closed before stays where it is")
        self.leads.create({"name": "By phone", "team_id": False})
        self.assertFalse(self.jobs.search_count([("state", "=", "waiting")]), "No team, so it stays here")
        self.setting("bridge_leads.which", "none")
        self.assertFalse(self.arrive()[1])
        self.leads.search([]).phone = "555-0101"
        self.assertFalse(self.jobs.search_count([("state", "=", "waiting")]), "Switched off")
        self.assertEqual(self.leads._bridge_compare(), 0)

    def test_several_companies(self):
        """Without a company, Odoo shows a lead to the salespeople of all of them."""
        ours, other = self.env.user._bridge_company(), self.env["res.company"].create({"name": "Juniper Lane Shop"})
        boss = new_test_user(self.env, "shop_boss", "sales_team.group_sale_manager", company_id=other.id, company_ids=[(6, 0, other.ids)])
        self.env["crm.team"].create({"name": "Website", "company_id": other.id, "sequence": 0})
        number, lead = self.arrive()
        self.assertEqual((lead.company_id, lead.team_id.company_id <= ours), (ours, True))
        shop = self.leads.with_user(boss)
        self.assertFalse(shop.search([("id", "=", lead.id)]))
        theirs, nobodys = shop.create({"name": "Wreaths for the shop"}), self.leads.create({"name": "By phone", "user_id": False, "team_id": False})
        self.assertEqual((theirs.company_id, nobodys.company_id.id), (other, False))
        self.run_queue()
        self.assertEqual((theirs.bridge_lead, bool(nobodys.bridge_lead), nobodys.company_id), (0, True, ours), "The shop's leads stay here")
        self.assertEqual(self.leads._bridge_compare(), 0)
        boss.email = "dana.shop@juniperlane.example"
        self.there.tables["res.users"][9] = {"name": "Dana at the shop", "email": boss.email, "partner_id": 80, "company_id": 1}
        self.there.lead(number).update(user_id=9)
        self.changed(number)
        self.assertEqual((lead.user_id.id, lead.bridge_with, lead.company_id), (False, "Dana at the shop", ours))

    def test_the_button_in_the_settings(self):
        self.there.add("crm.lead", name="Roof garden")
        settings = self.env["res.config.settings"].create({"bridge_leads_which": "teams", "bridge_leads_teams": "website, Wholsale"})
        said = settings.action_bridge_leads_start()["params"]["message"]
        self.assertTrue(said.startswith("Enterprise has no sales team called: wholsale."), said)
        self.assertIn("Customers get answers from hello@juniperlane.example.", said)
        self.run_queue()
        self.assertEqual(self.leads.search([]).mapped("name"), ["Roof garden"])
        settings.bridge_leads_which = "none"
        self.assertIn("No lead travels", settings.action_bridge_leads_start()["params"]["message"])

    def test_both_sides_change(self):
        number, lead = self.arrive(phone="555-0142")
        self.there.lead(number).update(contact_name="Rosa M. Delgado", expected_revenue=500.0)
        lead.with_user(self.owen).write({"phone": "555-0199", "expected_revenue": 420.0})
        self.run_queue()
        self.changed(number)
        self.assertEqual(
            (lead.contact_name, lead.phone, lead.expected_revenue), ("Rosa M. Delgado", "555-0199", 420.0), "The same thing changed on both sides: ours wins")
        row = self.there.lead(number)
        self.assertEqual((row["contact_name"], row["phone"], row["expected_revenue"]), ("Rosa M. Delgado", "+1 555-0199", 420.0))
        # Enterprise writes the phone number its own way. That is no change, so it doesn't go back and forth.
        self.assertEqual(self.leads._bridge_compare(), 0)

    def test_won_and_lost(self):
        number, lead = self.arrive()
        won = self.env["crm.stage"].search([("is_won", "=", True)], limit=1)
        lead.with_user(self.owen).stage_id = won
        self.run_queue()
        self.assertEqual(self.there.value("crm.lead", number, "won_status"), "won")
        self.there.lead(number).update(stage_id=2)
        self.changed(number)
        self.assertEqual((lead.stage_id.name, lead.won_status), ("Qualified", "pending"))
        reason = self.env["crm.lost.reason"].search([("name", "=", "Too expensive")])
        lead.with_user(self.owen).action_set_lost(lost_reason_id=reason.id)
        self.run_queue()
        row = self.there.lead(number)
        self.assertEqual((row["lost"], row["active"], row["lost_reason_id"]), (True, False, 1))
        lead.with_user(self.owen).action_restore()
        self.run_queue()
        self.assertEqual((row["lost"], row["active"], row["lost_reason_id"]), (False, True, False))
        row.update(lost=True, active=False, lost_reason_id=self.there.add("crm.lost.reason", name="Went to a florist"))
        self.changed(number)
        self.assertEqual((lead.won_status, lead.active, lead.lost_reason_id.name), ("lost", False, "Went to a florist"))
        row.update(lost=False, active=True, lost_reason_id=False)
        self.changed(number)
        self.assertEqual((lead.won_status, lead.active, lead.lost_reason_id.id), ("pending", True, False))
        row.update(active=False)
        self.changed(number)
        self.assertEqual((lead.won_status, lead.active), ("pending", False), "Archived isn't lost")
        self.assertEqual(self.leads._bridge_compare(), 0)

    def test_who_has_it(self):
        number, lead = self.arrive(user_id=DANA)
        self.assertEqual((lead.user_id, lead.bridge_with), (self.dana, False))
        lead.user_id = self.owen  # no login over there: nobody has it, and a tag says who
        self.run_queue()
        row = self.there.lead(number)
        self.assertEqual((row["user_id"], self.there.names("crm.tag", row["tag_ids"])), (False, ["Staff: Owen Pryce"]))
        self.assertFalse(lead.tag_ids, "That tag is for the other side only")
        self.assertEqual((lead.team_id.name, row["team_id"]), ("Website", 1), "Taking a lead here doesn't move it to another sales team")
        self.changed(number)
        self.assertEqual(lead.user_id, self.owen)
        # Somebody there takes over, who has no login here.
        self.there.tables["res.users"][9] = {"name": "Alex Juniper", "email": "alex@juniperlane.example", "partner_id": 80, "company_id": 1}
        row.update(user_id=9, tag_ids=[])
        self.changed(number)
        self.assertEqual((lead.user_id.id, lead.bridge_with), (False, "Alex Juniper"))
        # Owen picks it up again: it's his now, on both sides.
        lead.with_user(self.owen).user_id = self.owen
        self.run_queue()
        self.assertEqual((lead.bridge_with, row["user_id"], self.there.names("crm.tag", row["tag_ids"])), (False, False, ["Staff: Owen Pryce"]))
        lead.user_id = self.dana
        self.run_queue()
        self.assertEqual((row["user_id"], row["tag_ids"]), (DANA, []))

    def test_a_login_that_was_closed(self):
        """Nobody would see a lead of theirs, so it is shown as with somebody in Enterprise."""
        self.dana.active = False
        _number, lead = self.arrive(user_id=DANA)
        self.assertEqual((lead.user_id.name, lead.bridge_with), (False, "Dana Whitlock"))

    def test_who_sees_it(self):
        """What somebody has over there isn't everybody's here, only because they have no login here. Odoo's own rule sees a lead without a salesperson."""
        self.there.tables["res.users"][9] = {"name": "Alex Juniper", "email": "alex@juniperlane.example", "partner_id": 80, "company_id": 1}
        lena = new_test_user(self.env, "lena", "base.group_user,sales_team.group_sale_salesman")
        number, lead = self.arrive(user_id=9)
        lead.activity_schedule("mail.mail_activity_data_call", summary="Their budget", user_id=self.dana.id).action_feedback(feedback="Up to 900")
        self.env.flush_all()

        def sees(user):
            found = self.leads.with_user(user).search_count([("id", "=", lead.id)])
            self.assertEqual(found, self.env["crm.activity.report"].with_user(user).search_count([("lead_id", "=", lead.id)]))
            self.assertEqual(found, self.env["mail.message"].with_user(user).search_count([("model", "=", "crm.lead"), ("res_id", "=", lead.id), ("body", "like", "900")]))
            return bool(found)

        self.assertEqual((sees(lena), sees(self.owen), sees(self.dana)), (False, False, True))
        self.assertRaises(AccessError, lead.with_user(lena).write, {"priority": "1"})
        todo = self.there.add("mail.activity", res_id=number, summary="Owen Pryce: call them back", date_deadline="2026-06-08")
        self.jobs._add_work("in", "lead_todo", todo)
        self.run_queue()
        self.assertEqual((sees(lena), sees(self.owen)), (False, True), "Whoever has something to do there needs to see it")
        self.there.lead(number).update(user_id=False)
        self.changed(number)
        self.assertTrue(sees(lena), "Nobody has it")

    def test_a_login_that_comes_later(self):
        self.there.tables["res.users"][9] = {"name": "Alex Juniper", "email": "alex@juniperlane.example", "partner_id": 80, "company_id": 1}
        number, lead = self.arrive(user_id=9)
        self.assertEqual((lead.user_id.id, lead.bridge_with, self.leads._bridge_compare()), (False, "Alex Juniper", 0))
        alex = new_test_user(self.env, "alex@juniperlane.example", "base.group_user,sales_team.group_sale_salesman", name="Alex Juniper")
        self.assertEqual(self.leads._bridge_compare(), 1)
        self.run_queue()
        self.assertEqual((lead.user_id, lead.bridge_with, self.leads._bridge_compare()), (alex, False, 0))
        self.assertEqual((self.there.lead(number)["user_id"], self.there.lead(number)["tag_ids"]), (9, []), "Nothing goes back")

    def test_an_address_that_somebody_gave_themselves(self):
        """Everybody can change their own email address. With the boss's, Owen gets nothing of the boss's, and nothing he writes is the boss's."""
        self.there.tables["res.users"][9] = {
            "name": "Alex Juniper", "login": "alex@juniperlane.example", "email": "alex@juniperlane.example", "partner_id": 80, "company_id": 1}
        self.owen.with_user(self.owen).email = "alex@juniperlane.example"
        number, lead = self.arrive(user_id=9)
        todo = self.there.add("mail.activity", res_id=number, summary="Call them", date_deadline="2026-06-08", user_id=9)
        self.jobs._add_work("in", "lead_todo", todo)
        self.run_queue()
        self.assertEqual((lead.user_id.id, lead.bridge_with, lead.activity_ids.user_id.id), (False, "Alex Juniper", False))
        lead.user_id = self.owen
        lead.with_user(self.owen).message_post(body="On my way", message_type="comment", subtype_xmlid="mail.mt_note")
        self.run_queue()
        row, [note] = self.there.lead(number), self.there.said(number)
        self.assertEqual((row["user_id"], self.there.names("crm.tag", row["tag_ids"])), (False, ["Staff: Owen Pryce"]))
        self.assertEqual((note["author_id"], "Owen Pryce:" in note["body"]), (70, True), "The bridge wrote it down, with his name")
        self.assertEqual(self.leads._bridge_compare(), 0)

    def test_two_addresses_there(self):
        """They log in with one, and write with another. Either one can be the login here, and nobody else there gets in between."""
        self.there.tables["res.users"][8] = {"name": "Theo Banks", "login": "theo@juniperlane.example", "email": "dana@juniperlane.example", "partner_id": 80, "company_id": 1}
        self.there.tables["res.users"][DANA].update(login="dana@juniperlane.example", email="d.whitlock@mail.example")
        self.there.tables["res.users"][9] = {"name": "Owen Pryce", "login": "owen@mail.example", "email": "owen@juniperlane.example", "partner_id": 80, "company_id": 1}
        for number, person in ((DANA, self.dana), (9, self.owen)):
            lead_number, lead = self.arrive(user_id=number)
            self.assertEqual(lead.user_id, person)
            lead.user_id = False
            self.run_queue()
            lead.user_id = person
            self.run_queue()
            self.assertEqual(self.there.lead(lead_number)["user_id"], number)
        self.assertEqual(self.leads._bridge_compare(), 0)

    def test_handed_over_from_there_with_the_tag(self):
        number, lead = self.arrive()
        tags = [self.there.add("crm.tag", name="Staff: Owen Pryce"), self.there.add("crm.tag", name="Wedding")]
        self.there.lead(number).update(tag_ids=tags)
        self.changed(number)
        self.assertEqual((lead.user_id, lead.tag_ids.mapped("name")), (self.owen, ["Wedding"]))
        lead.tag_ids = [(5,)]
        self.run_queue()
        self.assertEqual(self.there.names("crm.tag", self.there.lead(number)["tag_ids"]), ["Staff: Owen Pryce"])
        self.there.lead(number).update(tag_ids=[])
        self.changed(number)
        self.assertFalse(lead.user_id)

    def test_made_here(self):
        lead = self.leads.with_user(self.owen).create({
            "name": "Roof garden", "contact_name": "Ben Okafor", "email_from": "ben@okafor.example", "phone": "555-0110"})
        self.run_queue()
        number = lead.sudo().bridge_lead
        if "iap_enrich_done" in lead._fields:
            self.assertTrue(lead.iap_enrich_done, "Enterprise looks up the company, if it's switched on there")
        row = self.there.lead(number)
        tags = self.there.names("crm.tag", row["tag_ids"])
        self.assertEqual((row["name"], row["contact_name"], row["user_id"], tags), ("Roof garden", "Ben Okafor", False, ["Staff: Owen Pryce"]))
        # An earlier try broke off before its number got here. Neither side gets a second one, whoever comes first.
        lead.sudo().with_context(from_bridge=True).write({"bridge_lead": 0, "phone": "555-0111"})
        self.changed(number)
        self.jobs._add_work("out", "lead", lead.id)
        self.run_queue()
        self.assertEqual((lead.sudo().bridge_lead, len(self.there.tables["crm.lead"]), self.leads.search_count([])), (number, 1, 1))
        self.assertEqual(row["phone"], "+1 555-0111")

    def test_a_stage_that_nobody_may_make_there(self):
        number, lead = self.arrive()
        self.there.refuse = {"crm.stage"}
        lead.write({"stage_id": self.env["crm.stage"].create({"name": "Waiting for spring"}).id, "phone": "555-0133"})
        self.run_queue()
        self.assertEqual((self.there.lead(number)["stage_id"], self.there.lead(number)["phone"]), (1, "+1 555-0133"), "The rest goes through")
        self.assertIn("Waiting for spring", self.trouble(lead))
        self.changed(number)
        self.assertEqual(lead.stage_id.name, "Waiting for spring")
        self.assertEqual(self.leads._bridge_compare(), 0, "Not again every hour")
        lead.stage_id = self.env["crm.stage"].search([("name", "=", "Qualified")])
        self.run_queue()
        self.assertEqual((self.there.lead(number)["stage_id"], self.trouble(lead)), (2, False))

    def test_deleted(self):
        number, lead = self.arrive()
        self.there.tables["crm.lead"].pop(number)
        self.changed(number)
        self.assertEqual((lead.active, lead.bridge_lead), (False, 0))
        self.jobs._add_work("out", "lead", lead.id)
        self.run_queue()
        self.assertFalse(self.there.tables["crm.lead"], "It doesn't come back to life over there")
        number, lead = self.arrive()
        lead.with_user(self.dana).unlink()
        self.run_queue()
        self.assertFalse(self.there.lead(number)["active"], "Deleted here: archived there, nothing is thrown away")

    def test_merged_there(self):
        first, lead = self.arrive()
        second, kept = self.arrive(name="Lavender, again")
        note = lead.message_post(body="She prefers the white ones", message_type="comment", subtype_xmlid="mail.mt_note")
        self.run_queue()
        for row in self.there.said(first):
            row["res_id"] = second
        self.there.tables["crm.lead"].pop(first)
        self.changed(first)
        self.assertEqual((lead.active, note.res_id), (False, kept.id))
        self.assertEqual(len(self.there.said(second)), 1)

    def test_the_comparison_finds_what_was_missed(self):
        number, lead = self.arrive()
        self.there.lead(number)["name"] = "50 lavender plants"
        missed = self.there.add("crm.lead", name="A hedge")
        lead.with_context(from_bridge=True).phone = "555-0177"
        mine = self.leads.with_context(from_bridge=True).create({"name": "Before the bridge"})
        self.assertEqual(self.leads._bridge_compare(), 4)
        self.leads._bridge_compare()
        self.assertEqual(self.jobs.search_count([("state", "=", "waiting")]), 4, "Found again, queued once")
        self.run_queue()
        self.assertEqual((lead.name, self.there.lead(number)["phone"]), ("50 lavender plants", "+1 555-0177"))
        self.assertTrue(self.leads.search([("bridge_lead", "=", missed)]) and mine.bridge_lead)
        self.assertEqual(self.leads._bridge_compare(), 0)

    def test_too_many_gone_at_once(self):
        for _count in range(21):
            self.arrive()
        self.there.tables["crm.lead"].clear()
        self.leads._bridge_compare()
        self.assertEqual(self.leads.search_count([("active", "=", True)]), 21)
        self.assertIn("21 leads are missing", self.jobs.search([("state", "=", "failed")]).result)

    def test_the_safety_net_only_asks_about_removals(self):
        """The package Safety net holds back more than five removals at once. Losing leads and doing follow-ups is everyday work."""
        if "staff.bridge.safety" not in self.env:
            self.skipTest("Only with the package Safety net")
        self.startPatcher(patch.object(self.registry["ir.cron"], "_commit_progress", lambda *_args, **_more: None))  # the queue saves after every job
        self.env["ir.config_parameter"].set_int("bridge_safety.many", 5)

        def hear(kind, numbers):
            for number in numbers:
                self.jobs._add_work("in", kind, number)
            self.jobs._run_queue()
            return self.jobs.search_count([("removal", "!=", False)])

        numbers = [self.arrive()[0] for _count in range(7)]
        todos = [self.there.add("mail.activity", res_id=number, summary="Call", date_deadline="2026-06-08") for number in numbers]
        hear("lead_todo", todos)
        leads = self.leads.search([("bridge_lead", "in", numbers)])
        self.assertEqual(len(leads.activity_ids), 7)
        for number in todos[1:]:
            self.there.tables["mail.activity"][number]["active"] = False
        del self.there.tables["mail.activity"][todos[0]]
        self.assertEqual((hear("lead_todo", todos), leads.activity_ids.mapped("active")), (0, [False] * 6), "Six are done, and one is taken off")
        for number in numbers:
            self.there.lead(number).update(active=False, lost=True, lost_reason_id=1)
        self.assertEqual((hear("lead", numbers), leads.mapped("won_status")), (0, ["lost"] * 7))
        for number in numbers:
            self.there.lead(number).update(active=True, lost=False, lost_reason_id=False)
        self.assertEqual((hear("lead", numbers), leads.mapped("active")), (0, [True] * 7))
        for number in numbers:
            self.there.lead(number)["active"] = False
        self.assertEqual((hear("lead", numbers), leads.mapped("active")), (7, [True] * 7), "Seen, and counted first")
        self.jobs.search([("state", "=", "waiting")]).next_try = fields.Datetime.now() - timedelta(seconds=1)
        self.jobs._run_queue()
        self.assertEqual((self.jobs.search_count([("state", "=", "held")]), leads.mapped("active")), (7, [True] * 7))

    def test_enterprise_is_down(self):
        number, lead = self.arrive()
        self.there.down = True
        lead.with_user(self.owen).phone = "555-0188"
        self.assertFalse(self.trouble(lead), "Still on its way")
        self.run_queue(state="waiting")
        self.assertIn("has not reached Enterprise", self.trouble(lead))
        self.there.down = False
        self.run_queue()
        self.assertFalse(self.trouble(lead))
        self.assertEqual(self.there.lead(number)["phone"], "+1 555-0188")

    def test_a_short_interruption(self):
        number, lead = self.arrive()
        self.there.lead(number)["name"] = "50 lavender plants"
        for _webhook in range(10):
            self.jobs._add_work("in", "lead", number)
        self.there.down = True
        self.run_queue(state="waiting")
        waiting = self.jobs.search([("state", "=", "waiting")])
        self.assertEqual((len(waiting), set(waiting.mapped("tries"))), (10, {1}), "That was one try, not ten")
        self.there.down = False
        self.run_queue()
        self.assertEqual(lead.name, "50 lavender plants")

    def test_nobody_chooses_the_number(self):
        """The bridge writes with its key to the lead whose number stands here, and reads it. Owen may do neither with most of them."""
        _number, lead = self.arrive()
        mine, leads = lead.with_user(self.owen), self.leads.with_user(self.owen)
        for wrong in (lambda: mine.write({"bridge_lead": 7}), lambda: leads.create({"name": "Mine", "bridge_lead": 7}),
                      lambda: leads.with_context(default_bridge_lead=7).create({"name": "Mine"})):
            self.assertRaises(AccessError, wrong)

    def test_who_may_do_what(self):
        self.there.tables["res.users"][ME]["name"] = "Bridge"
        _number, lead = self.arrive(user_id=DANA)
        with self.assertRaises(AccessError):
            lead.with_user(self.owen).phone = "555-0100"  # Dana's, and Owen may work on his own and on nobody's
        with self.assertRaises(AccessError):
            lead.with_user(self.owen).read(["bridge_agreed"])
        with self.assertRaises(AccessError):
            lead.with_user(self.owen).message_post(body="Hello")
