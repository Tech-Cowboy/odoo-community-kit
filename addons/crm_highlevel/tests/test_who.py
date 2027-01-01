from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests import new_test_user, tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestWho(Nursery):
    """Who hears of it, who sees it, and who can't slip anything in."""

    def test_whoever_connected_it_has_left(self):
        new_test_user(self.env, "owen@juniperlane.example", "base.group_user,base.group_system", notification_type="inbox")
        self.start()
        self.boss.active = False
        self.there.key = "another-one"
        self.look()
        heard = self.env["mail.notification"].sudo().search([("mail_message_id.subject", "=", "GoHighLevel and Odoo are not in step")])
        self.assertIn("owen@juniperlane.example", heard.res_partner_id.user_ids.mapped("login"))
        self.assertNotIn(self.dana.partner_id, heard.res_partner_id)

    def test_a_login_that_only_looks_alike(self):
        self.there.user("John Smith", "john_smith@juniperlane.example")
        new_test_user(self.env, "john.smith@juniperlane.example", "base.group_user,sales_team.group_sale_salesman")
        code = self.comes_in(assignedTo=list(self.there.users)[-1])
        self.start()
        self.assertRecordValues(self.lead(code), [{"user_id": False, "highlevel_owner": "John Smith"}])

    def test_the_diary_belongs_to_the_company(self):
        code = self.comes_in()
        self.start()
        self.lead(code).with_user(self.dana).message_post(body="Only for us", message_type="comment", subtype_xmlid="mail.mt_note")
        self.round()
        other = self.env["res.company"].create({"name": "Second Garden"})
        rosa = new_test_user(self.env, "rosa@second.example", "base.group_user,base.group_system", company_id=other.id, company_ids=[(6, 0, other.ids)])
        for model in ("highlevel.trip", "highlevel.twin", "highlevel.account"):
            self.assertTrue(self.env[model].with_user(self.boss).search([]), model)
            self.assertFalse(self.env[model].with_user(rosa).search([]), model)

    def test_connected_again_under_another_company(self):
        """The teams are still there and belong to the first company. So does what comes in from now on."""
        code = self.comes_in()
        self.start()
        first, other = self.account.company_id, self.env["res.company"].create({"name": "Second Garden"})
        self.boss.write({"company_ids": [(4, other.id)]})
        self.accounts.disconnect()
        new = self.comes_in("Nora Finch", phone="")
        self.accounts = self.accounts.with_context(allowed_company_ids=[other.id, first.id])
        self.start()
        self.assertFalse(self.account.trouble)
        self.assertEqual((self.lead(code) | self.lead(new)).company_id, first)
        self.assertTrue(self.lead(new))

    def test_an_email_address_of_a_team_slips_nothing_in(self):
        """What a team fills in for leads from incoming mail is written by whoever may change the team."""
        code = self.comes_in("Nora Finch", pipeline=self.shop, phone="")
        self.start()
        lead = self.env["crm.lead"].sudo().message_new(
            {"subject": "Hello", "from": "ivy@calder.example", "author_id": False},
            custom_values={"highlevel_id": code, "highlevel_contact": "x", "highlevel_kept": True, "type": "opportunity"})
        self.assertFalse(lead.highlevel_id or lead.highlevel_contact or lead.highlevel_kept)

    # ------------------------------------------------------------ a yes, and a slow account
    def test_a_yes_counts_until_all_are_put_away(self):
        for number in range(120):
            self.comes_in(f"Ivy{number} Calder", phone=f"+1312555{number:04}")
        self.start()
        self.older()
        mine = self.leads.search([("highlevel_id", "!=", False)])
        self.there.opportunities.clear()
        self.look()
        self.accounts.decide(True)
        for _look in range(4):
            self.look()
            self.assertFalse(self.account.question)
        self.assertFalse(any(mine.mapped("active")))
        self.assertFalse(self.account.allowed, "And the next time it asks again")

    def test_reading_alone_takes_more_than_a_minute(self):
        """An account with a lot in it, or a slow day. The look gets to its end all the same."""
        code = self.comes_in()
        self.there.task(self.there.opportunities[code]["contactId"], "Call Ivy", "2027-01-08T15:00:00.000Z", self.dana_there)
        self.start()
        clock, answer = [0], self.there.answer

        def slow(*words):
            clock[0] += 70
            return answer(*words)

        before = self.account.last_look = fields.Datetime.now() - timedelta(days=1)
        with patch("odoo.addons.crm_highlevel.models.account.time.monotonic", lambda: clock[0]), patch.object(self.there, "answer", slow):
            self.there.change(code, monetaryValue=77)
            self.round()
        self.assertEqual(self.lead(code).expected_revenue, 77)
        self.assertGreater(self.account.last_look, before)
