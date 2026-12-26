from odoo.tests import TransactionCase, tagged

from odoo.addons.web_timebar.tests.common import check_ends


@tagged("post_install", "-at_install")
class TestShifts(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.owen, cls.lena = cls.env["hr.employee"].create([{"name": "Owen Pryce"}, {"name": "Lena Marsh"}])
        cls.shift = cls.env["staff.shift"].create({"name": "Greenhouse", "start": "2027-03-08 15:00:00", "stop": "2027-03-08 23:00:00", "needed": 3, "employee_ids": [(6, 0, (cls.owen | cls.lena).ids)]})

    def test_ends(self):
        check_ends(self, self.shift, "start", "stop", "2027-03-08 13:00:00", "2027-03-09 01:00:00")

    def test_undo_keeps_who_was_there_as_well(self):
        """Owen's shift is given to Lena, who has it already. Undo: both of them again."""
        before = self.shift.timebar_change({"employee_ids": [(3, self.owen.id), (4, self.lena.id)]})
        self.assertEqual(self.shift.employee_ids, self.lena)
        self.shift.write(before)
        self.assertEqual(self.shift.employee_ids, self.owen | self.lena)

    def test_comes_off_cleanly(self):
        """The schedule of the bridge opens as a calendar again."""
        action = self.env.ref("bridge_shifts.action_shifts")
        self.assertIn("timebar", action.view_mode)
        views = self.env["ir.ui.view"].search([("type", "=", "timebar"), ("model", "=", "staff.shift")])
        views.unlink()
        self.assertNotIn("timebar", action.view_mode)
        self.assertEqual(action.view_mode.split(",")[0], "calendar")
