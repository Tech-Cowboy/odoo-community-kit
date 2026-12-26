from odoo.tests import TransactionCase, tagged

from odoo.addons.week_schedule_bridge import uninstall_hook


@tagged("post_install", "-at_install")
class TestUninstall(TransactionCase):

    def test_the_week_schedule_gets_its_pages_back(self):
        pages = self.env.ref("week_schedule.action_schedule") + self.env.ref("week_schedule.action_coming")
        self.assertEqual(pages.mapped("res_model"), ["staff.shift"] * 2)
        uninstall_hook(self.env)
        self.assertEqual(pages.mapped("res_model"), ["week.shift"] * 2)
