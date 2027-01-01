from datetime import timedelta
from unittest.mock import patch

import requests

from odoo import fields
from odoo.tests import tagged

from ..models.api import HighLevel
from .common import Nursery


@tagged("post_install", "-at_install")
class TestGoingOut(Nursery):
    def setUp(self):
        super().setUp()
        self.code = self.comes_in(assignedTo=self.dana_there)
        self.start()
        self.mine = self.lead(self.code).with_user(self.dana)
        self.it = self.there.opportunities[self.code]

    def person(self):
        return self.there.contacts[self.it["contactId"]]

    def test_whoever_works_in_odoo_moves_it_on(self):
        self.mine.stage_id = self.stage("Site visit")
        self.assertEqual(self.mine.highlevel_line, "The last change is on its way to GoHighLevel.")
        self.assertEqual(self.mine.highlevel_mark, "moves", "The sign says the same as the words")
        self.round()
        self.assertEqual(self.it["pipelineStageId"], self.yard["stages"][1]["id"])
        self.assertEqual(self.asked(), [("PUT", f"/opportunities/{self.code}")], "One call, and not one for the contact")
        self.assertEqual(self.mine.highlevel_line, "In step with GoHighLevel")
        self.assertEqual(self.mine.highlevel_mark, "well")
        self.assertRecordValues(self.trips[0], [{"way": "out", "state": "done", "words": "Moved to Site visit"}])

    def test_changed_and_changed_back(self):
        self.mine.expected_revenue = 5
        self.mine.expected_revenue = 1200
        self.round()
        self.assertFalse(self.asked())
        self.assertFalse(self.trips.filtered(lambda trip: trip.way == "out"), "No line in the diary for nothing")

    def test_worth_name_and_contact(self):
        self.mine.write({
            "expected_revenue": 6100, "name": "Patio and path", "email_from": "ivy.calder@calder.example", "phone": "(312) 555-0177", "partner_name": "Calder"})
        self.round()
        self.assertEqual((self.it["monetaryValue"], self.it["name"]), (6100, "Patio and path"))
        person = self.person()
        self.assertEqual((person["email"], person["phone"], person["companyName"]), ("ivy.calder@calder.example", "+13125550177", "Calder"))
        self.assertEqual(self.person()["name"], "Ivy Calder")
        self.there.calls.clear()
        self.look()
        self.assertFalse(self.asked(), "The other way of writing a phone number is no change")
        self.assertEqual(self.mine.phone, "(312) 555-0177")

    def test_won_and_lost(self):
        self.mine.action_set_won()
        self.assertEqual(self.mine.stage_id.highlevel_id, f"{self.yard['id']}/won", "The Won of this pipeline, not the general one")
        self.round()
        self.assertEqual((self.it["status"], self.it["pipelineStageId"]), ("won", self.yard["stages"][0]["id"]))
        self.mine.stage_id = self.stage("Quote sent")
        self.round()
        self.assertEqual((self.it["status"], self.it["pipelineStageId"]), ("open", self.yard["stages"][2]["id"]))
        self.mine.action_set_lost(lost_reason_id=self.env["crm.lost.reason"].search([("name", "=ilike", "Too expensive")]).id)
        self.round()
        self.assertEqual((self.it["status"], self.it["lostReasonId"]), ("lost", self.price))
        self.mine.action_restore()
        self.round()
        self.assertEqual((self.it["status"], self.it["lostReasonId"]), ("open", None))
        self.mine.action_archive()
        self.round()
        self.assertEqual(self.it["status"], "abandoned")
        self.look()
        self.assertFalse(self.mine.active)

    def test_a_reason_that_only_odoo_has(self):
        self.mine.action_set_lost(lost_reason_id=self.env["crm.lost.reason"].create({"name": "Moved away"}).id)
        self.round()
        self.assertEqual(self.there.reasons[self.it["lostReasonId"]]["name"], "Moved away")

    def test_another_salesperson(self):
        self.there.user("Alex Juniper", "alex@juniperlane.example")
        self.look()
        self.mine.user_id = self.boss
        self.round()
        self.assertEqual(self.there.users[self.it["assignedTo"]]["name"], "Alex Juniper")
        self.mine.user_id = self.lena  # who has no login there
        self.round()
        self.assertEqual(self.there.users[self.it["assignedTo"]]["name"], "Alex Juniper")
        self.assertEqual(self.mine.highlevel_owner, "Alex Juniper", "The lead says who has it there")
        self.assertIn("Lena Test has no login in GoHighLevel", self.trips[0].words)
        self.assertEqual(self.mine.team_id.name, "Landscaping", "Odoo would move it to Lena's own team")
        self.there.calls.clear()
        self.look()
        self.assertFalse(self.asked(), "It isn't tried again and again")

    def test_a_new_lead(self):
        team = self.mine.team_id
        lead = self.env["crm.lead"].with_user(self.dana).create({
            "name": "Hedge", "team_id": team.id, "stage_id": self.stage("Site visit").id, "contact_name": "Ben Ortiz", "email_from": "ben@ortiz.example",
            "phone": "(312) 555-0143", "expected_revenue": 900, "user_id": self.dana.id})
        self.assertEqual(lead.highlevel_line, "Goes to GoHighLevel in a moment.")
        self.round()
        it = self.there.opportunities[lead.highlevel_id]
        person = self.there.contacts[it["contactId"]]
        self.assertEqual((it["name"], it["monetaryValue"], it["status"], it["assignedTo"], it["source"]), ("Hedge", 900, "open", self.dana_there, "Odoo"))
        self.assertEqual(it["pipelineStageId"], self.yard["stages"][1]["id"])
        self.assertEqual((person["name"], person["email"], person["phone"]), ("Ben Ortiz", "ben@ortiz.example", "+13125550143"))
        self.look()
        self.assertEqual(self.leads.search_count([("contact_name", "=", "Ben Ortiz")]), 1, "It doesn't come back as a second one")

    def test_one_bad_lead_does_not_stall_the_rest(self):
        """A single lead that trips over something in Odoo used to stop the whole bridge, both ways. Now it is set aside and the others go on."""
        team = self.mine.team_id
        bad = self.env["crm.lead"].create({"name": "Bad", "team_id": team.id, "email_from": "bad@maple.example"})
        good = self.env["crm.lead"].create({"name": "Good", "team_id": team.id, "email_from": "good@maple.example"})
        real = type(self.account)._lead_out

        def boom(account, trip, api, again):
            if trip.number == bad.id:
                raise ValueError("something in Odoo went wrong for this one")
            return real(account, trip, api, again)

        with patch.object(type(self.account), "_lead_out", boom):
            self.round()
        self.assertTrue(good.highlevel_id, "the good lead still went out")
        self.assertFalse(bad.highlevel_id, "the bad one did not")
        self.assertEqual(self.trips.filtered(lambda trip: trip.number == bad.id and trip.kind == "lead").mapped("state"), ["stuck"])
        self.assertEqual((self.account.state, bool(self.account.trouble)), ("on", False), "the bridge did not stall")

    def test_a_contact_that_is_there_already(self):
        self.there.duplicates = True
        for values in ({"email_from": "IVY@calder.example"}, {"phone": "312-555-0142"}):
            lead = self.env["crm.lead"].create({"name": "One more", "team_id": self.mine.team_id.id, **values})
            self.round()
            self.assertEqual(lead.highlevel_contact, self.it["contactId"])
        self.assertEqual(len(self.there.contacts), 1)

    def test_one_opportunity_for_each_contact(self):
        """An account can allow only one for each contact and pipeline. Then the lead says so, in words that help."""
        lead = self.env["crm.lead"].create({"name": "One more", "team_id": self.mine.team_id.id, "email_from": "ivy@calder.example"})
        self.round()
        self.assertTrue(lead.highlevel_late)
        self.assertIn("Duplicate opportunities", lead.highlevel_line)
        self.assertEqual(self.trips[0].state, "stuck")
        self.there.calls.clear()
        self.look()
        self.assertFalse(self.asked(), "Refused is refused, for an hour")
        self.there.duplicates = True
        self.accounts.try_again(self.trips[0].id)
        self.round()
        self.assertEqual(lead.highlevel_line, "In step with GoHighLevel")

    def test_while_somebody_is_still_typing(self):
        lead = self.env["crm.lead"].create({"name": "Somebody called", "team_id": self.mine.team_id.id})
        self.round()
        self.assertFalse(lead.highlevel_id)
        lead.email_from = "nora@finch.example"
        self.round()
        self.assertEqual(self.there.contacts[lead.highlevel_contact]["email"], "nora@finch.example")

    def test_other_teams_stay_in_odoo(self):
        counter = self.env["crm.team"].create({"name": "Counter"})
        lead = self.env["crm.lead"].create({"name": "Only here", "team_id": counter.id, "email_from": "nora@finch.example"})
        self.round()
        self.look()
        self.assertFalse(lead.highlevel_id)
        self.assertFalse(lead.highlevel_line)

    def test_a_lead_that_joins_the_team(self):
        counter = self.env["crm.team"].create({"name": "Counter"})
        lead = self.env["crm.lead"].create({"name": "From the counter", "team_id": counter.id, "email_from": "nora@finch.example"})
        self.assertTrue(lead.stage_id.exists())
        lead.team_id = self.mine.team_id
        self.assertEqual(lead.stage_id, self.stage("New lead"), "It starts at the first step of that pipeline")
        self.round()
        self.assertIn(lead.highlevel_id, self.there.opportunities)

    def test_to_another_pipeline(self):
        self.accounts.start([self.yard["id"], self.shop["id"]])
        self.round()
        self.mine.write({"team_id": self.stage("Samples sent", self.shop).team_ids.id, "stage_id": self.stage("Samples sent", self.shop).id})
        self.round()
        self.assertEqual((self.it["pipelineId"], self.it["pipelineStageId"]), (self.shop["id"], self.shop["stages"][1]["id"]))

    def test_both_changed(self):
        """Different things: both stay. The same thing: Odoo wins."""
        self.mine.stage_id = self.stage("Quote sent")
        self.mine.expected_revenue = 2000
        self.there.change(self.code, pipelineStageId=self.yard["stages"][1]["id"], name="Patio, large")
        self.round()
        self.assertEqual(self.it["pipelineStageId"], self.yard["stages"][2]["id"])
        self.assertEqual((self.it["monetaryValue"], self.it["name"], self.mine.name), (2000, "Patio, large", "Patio, large"))

    def test_the_list_is_late(self):
        self.there.late = 100
        self.mine.stage_id = self.stage("Site visit")
        self.round()
        self.look()  # and the list still shows the step from before
        self.assertEqual(self.mine.stage_id.name, "Site visit")
        self.assertEqual(self.it["pipelineStageId"], self.yard["stages"][1]["id"])

    def test_deleted_here_is_given_up_there(self):
        self.mine.sudo().unlink()
        self.round()
        self.assertEqual(self.it["status"], "abandoned")
        self.look()
        self.assertFalse(self.lead(self.code), "It doesn't come back by itself")
        self.there.change(self.code, status="open")
        self.look()
        self.assertTrue(self.lead(self.code), "But when somebody opens it again, it does")

    def test_two_leads_become_one(self):
        counter = self.env["crm.team"].create({"name": "Counter"})
        other = self.env["crm.lead"].create({"name": "The same person", "team_id": counter.id, "expected_revenue": 5, "probability": 90})
        (other | self.mine.sudo())._merge_opportunity()
        self.round()
        left = (other | self.mine.sudo()).exists()
        self.assertEqual(len(left), 1)
        self.assertEqual(left.highlevel_id, self.code)
        self.assertEqual(self.it["status"], "open")

    def test_what_odoo_did_while_nobody_listened(self):
        self.accounts.pause()
        self.mine.stage_id = self.stage("Site visit")
        lead = self.env["crm.lead"].create({"name": "Hedge", "team_id": self.mine.team_id.id, "email_from": "ben@ortiz.example"})
        self.round()
        self.assertFalse(self.trips.filtered(lambda trip: trip.state == "wait"))
        self.assertEqual(self.it["pipelineStageId"], self.yard["stages"][0]["id"])
        self.accounts.go_on()
        self.round()
        self.assertEqual(self.it["pipelineStageId"], self.yard["stages"][1]["id"])
        self.assertIn(lead.highlevel_id, self.there.opportunities)

    # ------------------------------------------------------------ when it doesn't work
    def test_nobody_there(self):
        self.there.down = 1
        self.mine.stage_id = self.stage("Site visit")
        self.round()
        self.assertEqual(self.account.trouble_kind, "down")
        self.assertEqual(self.mine.highlevel_line, "The last change is waiting to go to GoHighLevel. GoHighLevel has a problem right now.")
        self.assertTrue(self.mine.highlevel_late)
        other = self.env["crm.lead"].create({"name": "Hedge", "team_id": self.mine.team_id.id, "email_from": "ben@ortiz.example"})
        self.assertIn("has a problem right now", other.highlevel_line, "Also at a lead that nobody has tried to send yet")
        self.round()
        self.assertEqual(self.it["pipelineStageId"], self.yard["stages"][0]["id"], "It waits a few minutes first")
        self.account.wait_until = self.trips.next_try = fields.Datetime.now() - timedelta(seconds=1)
        self.round()
        self.assertEqual(self.it["pipelineStageId"], self.yard["stages"][1]["id"])
        self.assertFalse(self.account.trouble)
        self.assertFalse(self.mine.highlevel_late)

    def test_it_arrived_but_the_answer_did_not(self):
        """The worst moment for a break: the lead is there, and Odoo doesn't know. It isn't made twice."""
        lead = self.env["crm.lead"].create({"name": "Hedge", "team_id": self.mine.team_id.id, "email_from": "ben@ortiz.example"})
        contact = self.there.contact("", "ben@ortiz.example")
        code = self.there.opportunity(contact, self.yard, name="Hedge")
        self.trips.filtered(lambda trip: trip.state == "wait").tries = 1
        self.round()
        self.assertEqual(lead.highlevel_id, code)
        self.assertEqual(len(self.there.opportunities), 2)

    def test_too_slow(self):
        """After 30 seconds nobody waits any longer. What was sent has arrived all the same, so the next try looks first, and makes nothing twice."""
        answer = HighLevel._send

        def slow(api, method, path, body, query, headers):
            found = answer(api, method, path, body, query, headers)
            if method == "POST" and not path.endswith("/search"):
                raise requests.ReadTimeout
            return found

        lead = self.env["crm.lead"].create({"name": "Hedge", "team_id": self.mine.team_id.id, "email_from": "ben@ortiz.example"})
        with patch.object(HighLevel, "_send", slow):
            for _what in ("the contact", "the opportunity"):
                self.accounts.look_now()
                self.round()
                self.assertEqual(self.account.trouble, "GoHighLevel does not answer right now.")
                self.assertFalse(lead.highlevel_id)
        self.accounts.look_now()
        self.round()
        self.assertFalse(self.account.trouble)
        [code] = [code for code, one in self.there.opportunities.items() if one["name"] == "Hedge"]
        self.assertEqual(lead.highlevel_id, code)
        self.assertEqual([one["email"] for one in self.there.contacts.values()].count("ben@ortiz.example"), 1)

    def test_too_many_calls(self):
        self.there.busy = 1
        self.mine.stage_id = self.stage("Site visit")
        self.round()
        self.assertEqual(self.it["pipelineStageId"], self.yard["stages"][1]["id"], "It waits ten seconds, and goes on")
        self.there.busy, self.there.today_left = 1, 0
        self.mine.stage_id = self.stage("Quote sent")
        self.round()
        self.assertGreater(self.account.wait_until, fields.Datetime.now() + timedelta(minutes=50), "Nothing for today, as long as GoHighLevel said")
        self.assertIn("too many calls today", self.account.trouble)

    def test_the_key_is_not_valid_any_more(self):
        self.there.key = "another-one"
        self.look()
        self.assertEqual(self.account.trouble_kind, "key")
        heard = self.env["mail.notification"].sudo().search([("res_partner_id", "=", self.boss.partner_id.id)])
        self.assertEqual(len(heard), 1)
        self.account.wait_until = False
        self.look()
        self.assertEqual(self.env["mail.notification"].sudo().search_count([("res_partner_id", "=", self.boss.partner_id.id)]), 1, "Once is enough")
        self.there.key = "made-up-key"
        self.account.wait_until = False
        self.look()
        self.assertFalse(self.account.trouble)
