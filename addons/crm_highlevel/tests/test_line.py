from datetime import timedelta

from odoo import fields
from odoo.tests import tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestLine(Nursery):
    """The line at a lead says how it is, and never that both are in step when they aren't."""

    def setUp(self):
        super().setUp()
        self.code = self.comes_in()
        self.start()
        self.mine = self.lead(self.code).with_user(self.dana)
        self.it = self.there.opportunities[self.code]

    def test_paused_and_disconnected(self):
        self.accounts.pause()
        self.mine.stage_id = self.stage("Site visit")
        self.assertIn("Paused", self.mine.highlevel_line)
        self.assertEqual(self.mine.highlevel_mark, "rests")
        new = self.env["crm.lead"].create({"name": "Hedge", "team_id": self.mine.team_id.id, "email_from": "ben@ortiz.example"})
        self.assertIn("Paused", new.highlevel_line)
        self.accounts.go_on()
        self.round()
        self.assertEqual(self.mine.highlevel_line, "In step with GoHighLevel")
        self.accounts.disconnect()
        self.mine.stage_id = self.stage("Quote sent")
        self.env.invalidate_all()
        self.assertIn("not connected", self.mine.highlevel_line)

    def test_a_pipeline_that_does_not_travel_any_more(self):
        self.accounts.start([self.shop["id"]])
        self.round()
        self.mine.expected_revenue = 5
        self.assertIn("does not travel", self.mine.highlevel_line)

    def test_somebody_archives_the_team(self):
        """Then its leads don't travel any more, until the pipeline is chosen again."""
        team = self.mine.team_id.with_user(self.boss)
        team.active = False
        self.mine.expected_revenue = 5
        self.look()
        self.assertFalse(self.asked("PUT"))
        self.assertTrue(self.mine.active, "And nothing is put away")
        self.assertIn("does not travel", self.mine.highlevel_line)
        self.assertFalse(self.account.trouble)
        self.accounts.start([self.yard["id"]])
        self.round()
        self.assertTrue(team.active)
        self.assertEqual(self.it["monetaryValue"], 5)
        self.assertEqual(self.mine.highlevel_line, "In step with GoHighLevel")

    def test_a_question_comes_first(self):
        self.mine.expected_revenue = 5
        self.account.question = {"what": "going", "count": 50, "names": []}
        self.env.invalidate_all()
        self.assertIn("administrator", self.mine.highlevel_line)

    def test_a_step_that_only_odoo_has(self):
        """What else changed goes along. The step waits for somebody, and it is not tried again every few minutes."""
        step = self.env["crm.stage"].create({"name": "Qualified", "team_ids": self.mine.team_id.ids})
        self.mine.write({"stage_id": step.id, "expected_revenue": 2500})
        self.round()
        self.assertEqual((self.it["monetaryValue"], self.it["pipelineStageId"]), (2500, self.yard["stages"][0]["id"]))
        self.assertTrue(self.mine.highlevel_late)
        self.assertIn("has no step “Qualified”", self.mine.highlevel_line)
        self.assertEqual(self.mine.highlevel_mark, "late")
        self.assertNotIn("Qualified", " ".join(self.trips.filtered(lambda trip: trip.state == "done").mapped("words")))
        self.there.calls.clear()
        lines = len(self.trips)
        self.look()
        self.assertEqual((len(self.trips), self.mine.stage_id, self.asked("GET")), (lines, step, [
            ("GET", "/opportunities/pipelines"), ("GET", "/opportunities/lost-reason"), ("GET", "/users/search")]))
        self.mine.stage_id = self.stage("Quote sent")
        self.round()
        self.assertEqual(self.it["pipelineStageId"], self.yard["stages"][2]["id"])
        self.assertEqual(self.mine.highlevel_line, "In step with GoHighLevel")

    def test_a_new_lead_in_a_step_that_only_odoo_has(self):
        step = self.env["crm.stage"].create({"name": "Phoned", "team_ids": self.mine.team_id.ids, "sequence": 0})
        lead = self.env["crm.lead"].create({"name": "Hedge", "team_id": self.mine.team_id.id, "stage_id": step.id, "email_from": "ben@ortiz.example"})
        self.round()
        self.assertEqual(self.there.opportunities[lead.highlevel_id]["pipelineStageId"], self.yard["stages"][0]["id"], "It begins at the first step there")
        self.assertIn("has no step “Phoned”", lead.highlevel_line)

    def test_many_that_wait_for_somebody_ask_only_once(self):
        """What a person has to settle is tried once an hour. That is no new change, so it isn't a question again and again."""
        step = self.env["crm.stage"].create({"name": "Qualified", "team_ids": self.mine.team_id.ids})
        for number in range(45):
            self.comes_in(f"Ivy{number} Calder", phone=f"+131255501{number:02}")
        self.look()
        self.leads.search([("highlevel_id", "!=", False)]).stage_id = step
        self.round()
        self.accounts.decide(True)
        self.round()
        self.assertEqual(self.trips.filtered(lambda trip: trip.state == "stuck").mapped("kind"), ["lead"] * 46)
        self.env.cr.execute("UPDATE highlevel_trip SET write_date = write_date - interval '2 hours'")
        self.look()
        self.assertFalse(self.account.question)

    # ------------------------------------------------------------ what is written while it is paused
    def test_a_note_during_a_pause(self):
        self.accounts.pause()
        note = self.mine.message_post(body="She called twice", message_type="comment", subtype_xmlid="mail.mt_note")
        self.round()
        self.assertFalse(self.there.notes)
        self.mine._message_update_content(note, body="She called three times")
        self.accounts.go_on()
        self.round()
        self.assertEqual([one["body"].strip() for one in self.there.notes.values()], ["She called three times"])

    # ------------------------------------------------------------ the day it came in
    def test_the_day_in_the_time_zone_of_the_account(self):
        code = self.comes_in("Nora Finch", phone="", createdAt="2025-03-03T02:30:00.000Z")  # half past eight in the evening in Chicago
        self.look()
        self.assertIn("03/02/2025", self.lead(code).message_ids[-1].body)
        self.assertEqual(self.lead(code).create_date, fields.Datetime.to_datetime("2025-03-03 02:30:00"))

    # ------------------------------------------------------------ the open address
    def test_the_address_is_called_all_the_time(self):
        """One look in 30 seconds is enough, however often somebody calls. A person who clicks "Look now" doesn't wait for that."""
        for _often in range(20):
            self.account._knock()
            self.round()
        looks = [path for _method, path in self.there.calls].count("/opportunities/pipelines")
        self.assertLessEqual(looks, 1)
        self.account.last_look = fields.Datetime.now() - timedelta(seconds=31)
        self.account._knock()
        self.round()
        self.assertEqual([path for _method, path in self.there.calls].count("/opportunities/pipelines"), looks + 1)
        self.accounts.look_now()
        self.round()
        self.assertEqual([path for _method, path in self.there.calls].count("/opportunities/pipelines"), looks + 2)

    def test_the_open_address_and_somebody_in_front_of_the_page(self):
        """The look that somebody clicked comes first. The page doesn't say "Looking" for half a minute, only because a workflow called too."""
        looks = self.env["highlevel.trip"].sudo().search
        self.look()
        self.account._knock()
        self.accounts.look_now()
        self.assertTrue(self.accounts.page()["looking"])
        self.round()
        self.assertFalse(self.accounts.page()["looking"])
        waiting = looks([("kind", "=", "look")])
        self.assertEqual(sorted(waiting.mapped("code")), ["knock", "knock again"])
        self.assertGreaterEqual(min(waiting.mapped("next_try")), self.account.last_look + timedelta(seconds=30), "They wait for their time")
