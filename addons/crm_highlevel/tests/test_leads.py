from datetime import date

from odoo.tests import tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestComingIn(Nursery):
    def test_a_form_becomes_a_lead(self):
        self.there.contact("Otto Brandt")  # a contact without an opportunity isn't a lead
        code = self.comes_in("ivy calder", step=1, worth=4800, assignedTo=self.dana_there, source="Website form", createdAt="2026-11-03T15:00:00.000Z")
        self.start()
        lead = self.lead(code)
        self.assertRecordValues(lead, [{
            "name": "Patio for ivy calder", "type": "opportunity", "expected_revenue": 4800, "contact_name": "Ivy Calder", "email_from": "ivy@calder.example",
            "phone": "+13125550142", "user_id": self.dana.id, "won_status": "pending", "active": True, "highlevel_owner": False}])
        self.assertEqual((lead.team_id.name, lead.stage_id.name, lead.source_id.name), ("Landscaping", "Site visit", "Website form"))
        self.assertEqual(lead.create_date.date(), date(2026, 11, 3), "It came in on that day, and not today")
        self.assertEqual(lead.highlevel_line, "In step with GoHighLevel")
        self.assertEqual(self.leads.search_count([("team_id", "=", lead.team_id.id)]), 1)

    def test_won_lost_and_given_up(self):
        won = self.comes_in("Ivy Calder", status="won")
        lost = self.comes_in("Ben Ortiz", status="lost", lostReasonId=self.price, phone="+13125550143")
        gave_up = self.comes_in("Cora Lind", status="abandoned", phone="+13125550144")
        self.start()
        self.assertRecordValues(self.lead(won), [{"won_status": "won", "active": True, "probability": 100}])
        self.assertEqual(self.lead(won).stage_id.name, "Won")
        self.assertRecordValues(self.lead(lost), [{"won_status": "lost", "active": False}])
        self.assertEqual(self.lead(lost).lost_reason_id.name.lower(), "too expensive")
        self.assertRecordValues(self.lead(gave_up), [{"won_status": "pending", "active": False}])

    def test_odoo_keeps_what_it_had(self):
        def looks(stage):
            return stage.name, stage.sequence, stage.is_won, stage.team_ids.ids

        before = self.env["crm.stage"].search([]).mapped(looks)
        teams = self.env["crm.team"].search([]).mapped("name")
        reasons = self.env["crm.lost.reason"].search_count([])
        self.start(self.yard, self.shop)
        after = self.env["crm.stage"].search([("highlevel_id", "=", False)]).mapped(looks)
        self.assertEqual(before, after)
        self.assertEqual(self.env["crm.team"].search([("highlevel_id", "=", False)]).mapped("name"), teams)
        self.assertEqual(self.env["crm.lost.reason"].search_count([]), reasons, "Odoo has a reason with this name already")
        self.assertEqual(len(self.env["crm.stage"].search([("name", "=", "New lead")])), 2, "Two pipelines, each with its own")

    def test_a_pipeline_shows_its_own_steps(self):
        self.start()
        team = self.env["crm.team"].search([("highlevel_on", "=", True)])
        shown = self.leads.with_context(default_team_id=team.id, show_team_switcher=True)._read_group_stage_ids(self.env["crm.stage"], [])
        self.assertEqual(shown.mapped("name"), ["New lead", "Site visit", "Quote sent", "Won"])
        other = self.env["crm.team"].search([("highlevel_on", "=", False)], limit=1)
        shown = self.leads.with_context(default_team_id=other.id, show_team_switcher=True)._read_group_stage_ids(self.env["crm.stage"], [])
        self.assertFalse(shown.filtered("highlevel_id"), "Other teams don't see them")

    def test_only_the_chosen_pipelines(self):
        self.comes_in("Ivy Calder", pipeline=self.shop)
        self.start(self.yard)
        self.assertFalse(self.leads.search([("highlevel_id", "!=", False)]))
        self.assertFalse(self.env["crm.team"].search([("name", "=", "Wholesale")]))

    def test_two_opportunities_of_one_contact(self):
        contact = self.there.contact("Ivy Calder", "ivy@calder.example")
        codes = [self.there.opportunity(contact, self.yard, name=name) for name in ("Patio", "Hedge")]
        self.start()
        self.assertEqual([self.lead(code).name for code in codes], ["Patio", "Hedge"])

    def test_what_changes_there_changes_here(self):
        code = self.comes_in(assignedTo=self.dana_there)
        self.start()
        lead = self.lead(code)
        self.there.change(code, pipelineStageId=self.yard["stages"][2]["id"], monetaryValue=5200.5, assignedTo=self.sam_there)
        self.there.contacts[self.there.opportunities[code]["contactId"]].update(companyName="Calder & Sons", phone="+13125550199")
        self.look()
        self.assertRecordValues(lead, [{
            "expected_revenue": 5200.5, "user_id": False, "highlevel_owner": "Sam Reed", "partner_name": "Calder & Sons", "phone": "+13125550199"}])
        self.assertEqual(lead.stage_id.name, "Quote sent")
        self.assertIn("moved to Quote sent", lead.message_ids[0].body)
        self.assertFalse(self.asked(), "Nothing goes back")
        self.assertIn("worth", self.trips[0].words.lower())

        self.there.change(code, status="won")
        self.look()
        self.assertRecordValues(lead, [{"won_status": "won", "probability": 100}])
        self.there.change(code, status="lost", lostReasonId=self.price)
        self.look()
        self.assertRecordValues(lead, [{"won_status": "lost", "active": False}])
        self.assertEqual((lead.stage_id.name, lead.lost_reason_id.name), ("Quote sent", "Too expensive"))
        self.there.change(code, status="open", lostReasonId=None)
        self.look()
        self.assertRecordValues(lead, [{"won_status": "pending", "active": True, "lost_reason_id": False}])
        self.assertGreater(lead.probability, 0)
        self.there.change(code, status="abandoned")
        self.look()
        self.assertRecordValues(lead, [{"won_status": "pending", "active": False}])
        self.assertFalse(self.asked())

    def test_somebody_without_a_login_here(self):
        """Who has it there stays at the lead, also when something goes there from here."""
        code = self.comes_in(assignedTo=self.sam_there)
        self.start()
        self.lead(code).expected_revenue = 900
        self.round()
        self.assertEqual(self.there.opportunities[code]["monetaryValue"], 900)
        self.assertEqual(self.lead(code).highlevel_owner, "Sam Reed")

    def test_a_won_step_that_somebody_changed_here(self):
        """Then a won one doesn't look won here. That is no reason to open it again there."""
        code = self.comes_in(status="won")
        self.start()
        self.stage("Won").is_won = False
        other = self.comes_in("Nora Finch", phone="", status="won")
        self.look()
        self.look()
        self.assertEqual({self.there.opportunities[one]["status"] for one in (code, other)}, {"won"})

    def test_nothing_changed_is_nothing_done(self):
        for number in range(3):
            self.comes_in(f"Ivy{number} Calder", phone=f"+1312555014{number}", worth=10.1)
        self.start()
        said = self.env["mail.message"].search_count([])
        self.look()
        self.assertEqual(self.env["mail.message"].search_count([]), said)
        self.assertFalse(self.asked())
        self.assertFalse(self.trips.filtered(lambda trip: trip.way == "out"))
        self.assertEqual(len(self.there.calls), 6, "Pipelines, reasons, people, opportunities, notes and tasks: one call each")

    def test_nobody_gets_an_email(self):
        self.dana.notification_type = "email"
        contact = self.env["res.partner"].create({"name": "Ivy Calder", "email": "ivy@calder.example"})
        code = self.comes_in(assignedTo=self.dana_there)
        self.there.task(self.there.opportunities[code]["contactId"], "Call Ivy", "2026-12-28T15:00:00.000Z", self.dana_there)
        self.there.note(self.there.opportunities[code]["contactId"], "Wants native plants", self.dana_there)
        before = self.env["mail.mail"].sudo().search_count([]), self.env["mail.notification"].sudo().search_count([])
        self.start()
        self.there.change(code, pipelineStageId=self.yard["stages"][1]["id"])
        self.look()
        self.assertEqual((self.env["mail.mail"].sudo().search_count([]), self.env["mail.notification"].sudo().search_count([])), before)
        self.assertNotIn(contact, self.lead(code).message_partner_ids)

    def test_a_login_in_odoo_keeps_its_address(self):
        """If the contact of a lead is somebody who logs in here, GoHighLevel can't change where Odoo sends their new password."""
        code = self.comes_in("Lena Marsh", email="lena@juniperlane.example")
        self.start()
        self.lead(code).with_context(highlevel_quiet=True).partner_id = self.lena.partner_id
        self.look()
        self.there.contacts[self.there.opportunities[code]["contactId"]]["email"] = "somebody@else.example"
        self.look()
        self.assertEqual(self.lena.email, "lena@juniperlane.example")

    def test_deleted_there_is_archived_here(self):
        keep, gone = self.comes_in(), self.comes_in("Ben Ortiz", phone="+13125550143")
        self.start()
        self.older()
        del self.there.opportunities[gone]
        self.look()
        self.assertTrue(self.lead(keep).active)
        self.assertRecordValues(self.lead(gone), [{"active": False, "won_status": "pending", "highlevel_gone": True}])
        self.assertIn("Not in GoHighLevel any more", self.lead(gone).highlevel_line)
        self.lead(gone).with_user(self.dana).action_unarchive()  # somebody wants it back
        self.round()
        lead = self.leads.search([("contact_name", "=", "Ben Ortiz")])
        self.assertIn(lead.highlevel_id, self.there.opportunities, "It is there again, as a new one")
        self.assertNotEqual(lead.highlevel_id, gone)
        self.assertFalse(lead.highlevel_gone)

    def test_moved_to_a_pipeline_that_does_not_travel(self):
        code = self.comes_in()
        self.start()
        self.older()
        self.there.change(code, pipelineId=self.shop["id"], pipelineStageId=self.shop["stages"][0]["id"])
        self.look()
        self.assertFalse(self.lead(code).active)
        self.there.change(code, pipelineId=self.yard["id"], pipelineStageId=self.yard["stages"][1]["id"])
        self.look()
        self.assertRecordValues(self.lead(code), [{"active": True, "highlevel_gone": False}])
        self.assertEqual(self.lead(code).stage_id.name, "Site visit")

    def test_steps_change_there(self):
        self.start()
        self.yard["stages"][1]["name"] = "Visit"
        self.yard["stages"].append({"id": "a-new-one", "name": "Won", "position": 3})
        gone = self.yard["stages"].pop(0)
        self.look()
        steps = self.env["crm.stage"].search([("highlevel_id", "like", self.yard["id"])])
        self.assertEqual(steps.mapped("name"), ["Visit", "Quote sent", "Won", "Deal won"])
        self.assertEqual(steps.mapped("is_won"), [False, False, False, True], "A step called Won is only a name there")
        self.assertFalse(self.env["crm.stage"].search([("highlevel_id", "like", gone["id"])]))
