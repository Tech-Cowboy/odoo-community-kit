from odoo.tests import tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestBrake(Nursery):
    """A lot at once is rarely what somebody wanted. Then everything waits for an administrator."""

    def setUp(self):
        super().setUp()
        self.codes = [self.comes_in(f"Ivy{number} Calder", phone=f"+13125550{number:03}") for number in range(100, 150)]
        self.start()
        self.older()
        self.mine = self.leads.search([("highlevel_id", "in", self.codes)])
        self.first = self.yard["stages"][0]["id"]

    def test_a_lot_is_missing(self):
        everything = dict(self.there.opportunities)
        self.there.opportunities.clear()
        self.look()
        self.assertEqual(self.account.question["what"], "missing")
        self.assertEqual(self.account.question["count"], 50)
        self.assertTrue(all(self.mine.mapped("active")))
        heard = self.env["mail.notification"].sudo().search([("res_partner_id", "=", self.boss.partner_id.id)])
        self.assertIn("50 leads are not in GoHighLevel any more", heard.mail_message_id.body)
        self.look()
        self.assertTrue(all(self.mine.mapped("active")), "It waits for the answer")
        self.there.opportunities.update(everything)
        self.accounts.decide(False)
        self.round()
        self.assertFalse(self.account.question, "It was only a bad moment")
        self.there.opportunities.clear()
        self.look()
        self.accounts.decide(True)
        self.round()
        self.assertFalse(any(self.mine.mapped("active")))

    def test_a_lot_changed_there(self):
        for code in self.codes:
            self.there.change(code, pipelineStageId=self.yard["stages"][1]["id"])
        self.look()
        self.assertEqual(self.account.question["what"], "coming")
        self.assertEqual(self.mine.stage_id.mapped("name"), ["New lead"])
        self.accounts.decide(True)
        self.round()
        self.assertEqual(self.mine.stage_id.mapped("name"), ["Site visit"])

    def test_a_lot_changed_here(self):
        self.mine.with_user(self.dana).write({"stage_id": self.stage("Quote sent").id})
        self.round()
        self.assertEqual(self.account.question["what"], "going")
        self.assertEqual({one["pipelineStageId"] for one in self.there.opportunities.values()}, {self.first})
        self.accounts.decide(True)
        self.round()
        self.assertEqual({one["pipelineStageId"] for one in self.there.opportunities.values()}, {self.yard["stages"][2]["id"]})

    def test_a_lot_changed_here_by_mistake(self):
        self.mine[:48].with_user(self.dana).write({"stage_id": self.stage("Quote sent").id})
        self.mine[48:].sudo().unlink()
        new = self.env["crm.lead"].create([
            {"name": f"List {number}", "team_id": self.mine[0].team_id.id, "email_from": f"n{number}@list.example"} for number in range(3)])
        self.round()
        self.accounts.decide(False)
        self.round()
        self.assertEqual(self.mine[:48].stage_id.mapped("name"), ["New lead"], "They are again what they are there")
        self.assertEqual({(one["pipelineStageId"], one["status"]) for one in self.there.opportunities.values()}, {(self.first, "open")})
        self.assertEqual(self.leads.search_count([("highlevel_id", "in", self.codes)]), 50, "And what was deleted is back")
        self.assertEqual(new.mapped("highlevel_kept"), [True] * 3)
        self.look()
        self.assertFalse(new.filtered("highlevel_id"))
        self.assertFalse(self.asked())

    def test_a_few_are_no_question(self):
        self.mine[:20].with_user(self.dana).write({"stage_id": self.stage("Quote sent").id})
        self.round()
        self.assertFalse(self.account.question)
        self.assertEqual(len(self.asked("PUT")), 20)


@tagged("post_install", "-at_install")
class TestLinked(Nursery):
    """Leads that lived in Odoo first, each with a worth and a phone that GoHighLevel doesn't have."""

    def setUp(self):
        super().setUp()
        self.here = self.env["crm.lead"].create([
            {"name": f"Hedge {number}", "type": "opportunity", "contact_name": f"Rowan {number}", "email_from": f"rowan{number}@vale.example",
             "phone": f"+1312555{number:04d}", "expected_revenue": 3000} for number in range(45)])
        for number in range(45):  # the same people are in GoHighLevel, but there only as a name and an email
            contact = self.there.contact(f"Rowan {number}", f"rowan{number}@vale.example", "")
            self.there.opportunity(contact, self.yard, 0, f"Hedge {number}", 0)

    def test_linking_is_no_change_of_somebody(self):
        """Each side gets what it lacks. An administrator started that after the preview said so, and isn't asked once more."""
        self.start()
        self.assertTrue(all(self.here.mapped("highlevel_id")))
        self.assertFalse(self.account.question)
        self.assertEqual({row["monetaryValue"] for row in self.there.opportunities.values()}, {3000})
        self.assertTrue(all(person["phone"] for person in self.there.contacts.values()))

    def test_taking_back_keeps_what_only_odoo_has(self):
        """GoHighLevel refused the phone numbers. When somebody then changes all of these leads by mistake, only that mistake is taken back."""
        self.there._change_contact = lambda *_code, **_all: (400, {"message": "Invalid phone number"})
        self.start()
        self.here.with_user(self.dana).stage_id = self.stage("Quote sent")
        self.round()
        self.assertEqual(self.account.question["what"], "going")
        self.accounts.decide(False)
        self.assertEqual(self.here.stage_id, self.stage("New lead"))
        self.assertEqual(set(self.here.mapped("expected_revenue")), {3000})
        self.assertTrue(all(self.here.mapped("phone")), "The numbers that only Odoo has are still here")
        self.assertTrue(all(self.here.mapped("email_from")))
        self.round()
        self.assertFalse(self.account.question, "And it doesn't ask again")
