from odoo.tests import tagged

from .common import NO, StaffCase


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

    def test_a_file_is_looked_at_again_after_it_was_moved(self):
        """What a line in ir.access.csv keeps closed stays closed, also for a file that comes from somewhere else."""
        self.env["ir.access"].create({"name": "Closed", "model_id": self.env.ref("base.model_ir_attachment").id, "operation": "cud", "domain": "[('res_field', '=', False)]"})
        file = self.by("Owen", self.env["ir.attachment"]).create({"name": "a.txt", "raw": "aGk="})
        with self.assertRaises(NO):
            file.write({"res_model": "res.partner", "res_id": self.users["Owen"].partner_id.id, "res_field": "image_1920"})

    def test_the_desk_opens_for_everybody(self):
        for who in ("Owen", "Dana", "Alex"):
            page = self.rpc(who, self.env["staff.desk"], "load")
            self.assertEqual(set(page), {"parts", "buttons"})
