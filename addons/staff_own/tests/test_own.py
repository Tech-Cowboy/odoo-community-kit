from odoo.tests import tagged

from .common import StaffCase


@tagged("post_install", "-at_install")
class TestOwn(StaffCase):

    def test_managers_are_told_except_whoever_does_it(self):
        told = self.by("Dana", self.env["staff.own"])._managers()
        self.assertIn(self.users["Alex"], told)
        self.assertNotIn(self.users["Dana"], told)
        self.assertFalse(told & (self.users["Owen"] | self.users["Lena"]))

    def test_managers_of_another_company_are_not_told(self):
        other = self.env["res.company"].create({"name": "Somewhere else"})
        self.users["Alex"].write({"company_ids": [(6, 0, other.ids)], "company_id": other.id})
        self.assertNotIn(self.users["Alex"], self.by("Dana", self.env["staff.own"])._managers())

    def test_the_desk_opens_for_everybody(self):
        for who in ("Owen", "Dana", "Alex"):
            page = self.rpc(who, self.env["staff.desk"], "load")
            self.assertEqual(set(page), {"parts", "buttons"})
