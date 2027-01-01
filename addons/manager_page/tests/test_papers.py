from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tools.mail import html_to_inner_content

from .common import ALL, PAGE, ManagerCase


@tagged("post_install", "-at_install")
class TestExpenses(ManagerCase):
    def setUp(self):
        super().setUp()
        self.needs("staff.cost")
        self.lena, self.dana = self.employee("lena"), self.employee("dana")

    def spend(self, who, price=20):
        cost = self.env["staff.cost"].with_user(self.users[who]).create({"name": "Gloves", "price": price, "note": "No receipt"})
        cost.action_send()
        return cost.sudo()

    def test_yes_and_undo(self):
        cost = self.spend("lena")
        row = self.row("dana", "expenses", cost)
        self.assertEqual((row["title"], row["chips"], row["quote"]), ("Lena Test", ["Without a receipt"], "No receipt"))
        answer = self.press("dana", "expenses", cost, "approve", seen=row["seen"])
        self.assertEqual((cost.state, cost.answered_by_id), ("approved", self.users["dana"]))
        said = self.undo("dana", "expenses", cost, "approve", answer)["say"]
        self.assertEqual((cost.state, self.part("dana", "expenses")["count"]), ("asked", 1))
        self.assertEqual(said, "It waits again, and Lena Test got a message about it.")
        told = self.told(self.users["lena"], cost)
        self.assertEqual(len(told), 2, "One that says yes, and one that takes it back")
        self.assertIn("You get it back", told[0])
        self.assertIn("isn't approved yet after all", html_to_inner_content(told[1]))
        self.assertIn("Gloves", told[1])

    def test_nobody_is_told_who_cant_read_it(self):
        """Lena has left, and her login is closed."""
        cost = self.spend("lena")
        self.users["lena"].active = False
        answer = self.press("dana", "expenses", cost, "approve")
        self.assertEqual(self.undo("dana", "expenses", cost, "approve", answer)["say"], "Undone. It waits again.")
        self.assertFalse(self.told(self.users["lena"], cost))

    def test_no_needs_a_reason(self):
        cost = self.spend("lena")
        with self.assertRaises(UserError):
            self.press("dana", "expenses", cost, "decline", "")
        self.press("dana", "expenses", cost, "decline", "Which plants were they for?")
        self.assertEqual((cost.state, cost.answer), ("declined", "Which plants were they for?"))

    def test_nobody_answers_their_own(self):
        cost = self.spend("dana")
        self.assertEqual(self.part("dana", "expenses")["count"], 0)
        self.assertTrue(self.press("dana", "expenses", cost, "approve")["gone"])
        self.assertEqual(cost.state, "asked")
        self.assertEqual(self.part("owen", "expenses")["count"], 0)


@tagged("post_install", "-at_install")
class TestPapers(ManagerCase):
    def test_remind(self):
        self.needs("staff.paper")
        self.employee("lena"), self.employee("owen")
        paper = self.env["staff.paper"].with_user(self.users["dana"]).create({"name": "Safety rules", "body": "<p>Wear shoes.</p>"})
        paper.action_ask()
        self.assertEqual(self.part("dana", "papers")["count"], 0, "They get a few days for it")
        ours = paper.sudo().sign_ids.filtered(lambda sign: sign.employee_id.user_id in self.users["lena"] | self.users["owen"])
        (paper.sudo().sign_ids - ours).unlink()
        ours.reminded_on = fields.Date.today() - timedelta(days=5)
        row = self.row("dana", "papers", paper)
        self.assertEqual((row["text"], row["chips"]), ("Still missing: Lena Test, Owen Test", ["0 of 2 signed"]))
        self.assertTrue(self.press("dana", "papers", paper, "remind")["gone"])
        self.assertEqual(set(ours.mapped("reminded_on")), {fields.Date.context_today(ours.with_context(tz="America/Chicago"))})
        for who in ("kim", "pat"):
            self.join(who, PAGE, *ALL)
        paper.with_user(self.users["kim"]).name = "Safety rules for the greenhouse"
        self.later(ours[0])
        self.assertEqual(self.press("pat", "papers", paper, "remind")["say"], "Dana Test was faster.", "And not whoever wrote the paper")
