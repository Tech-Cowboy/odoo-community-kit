from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestAddress(TransactionCase):

    def test_whose_login_is_whose(self):
        """In their preferences, everybody can write any email address. That must not make them somebody else in Enterprise."""
        owen = new_test_user(self.env, "Owen@juniperlane.example", "base.group_user", email="owen@juniperlane.example")
        lena = new_test_user(self.env, "lena", "base.group_user", email="lena@juniperlane.example")
        boss = new_test_user(self.env, "boss", "base.group_user,base.group_erp_manager", email="Alex <Alex@juniperlane.example>")
        self.assertEqual([one._bridge_address() for one in (owen, lena, boss)], ["owen@juniperlane.example", "lena", "alex@juniperlane.example"])
        for one in owen, lena:
            one.with_user(one).email = "alex@juniperlane.example"  # Odoo allows that
        self.assertEqual([one._bridge_address() for one in (owen, lena)], ["owen@juniperlane.example", "lena"])
        self.assertEqual(self.env["res.users"]._bridge_address(), "")
