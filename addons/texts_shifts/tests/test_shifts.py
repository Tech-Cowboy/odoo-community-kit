from datetime import timedelta

from odoo.tests import new_test_user, tagged

from odoo.addons.bridge_texts.tests.test_texts import TextCase


@tagged("post_install", "-at_install")
class TestShiftTexts(TextCase):

    def setUp(self):
        super().setUp()
        self.shift = self.env["staff.shift"].with_context(from_bridge=True).create({
            "name": "Greenhouse", "start": self.now + timedelta(days=1), "stop": self.now + timedelta(days=1, hours=4)})
        self.start = self.now

    def news(self):
        """What people hear after the short wait."""
        before = self.env["staff.text"].search([])
        self.clock(self.now + timedelta(minutes=3))
        self.run_queue()
        return [text.body.partition(": ")[2] for text in self.env["staff.text"].search([], order="id") - before]

    def test_new_changed_gone(self):
        self.shift.employee_ids = self.owen
        self.assertEqual(self.news(), ["You have a shift: Greenhouse, Wed, Jan 6, 12:00 PM to 4:00 PM"])
        self.shift.note = "Water everything"
        self.shift.stop += timedelta(hours=1)
        self.shift.stop += timedelta(hours=1)
        self.assertEqual(self.news(), ["Your shift has changed. It is now: Greenhouse, Wed, Jan 6, 12:00 PM to 6:00 PM"])
        self.shift.employee_ids = False
        self.assertEqual(self.news(), ["This shift is no longer yours: Greenhouse, Wed, Jan 6, 12:00 PM to 6:00 PM"])

    def test_back_and_forth_is_no_news(self):
        self.shift.employee_ids = self.owen
        self.shift.employee_ids = False
        self.assertEqual(self.news(), [])

    def test_deleted(self):
        self.shift.employee_ids = self.owen
        self.news()
        self.shift.unlink()
        self.assertIn("no longer yours", self.env["staff.text"].search([], limit=1).body)

    def test_what_people_do_themselves(self):
        user = new_test_user(self.env, "shift_owen", groups="base.group_user")
        self.owen.user_id = user
        self.shift.is_open = True
        self.shift.with_user(user).action_take()
        self.assertEqual(self.news(), [])
        self.shift.with_user(user).action_drop()
        self.assertEqual(self.news(), [])
