import re

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

from .. import uninstall_hook
from ..models.brand import SHEET
from ..models.colors import STOCK
from .common import BRAND, picture


@tagged("post_install", "-at_install")
class TestBrand(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.brand = cls.env["white.label"]._get()
        cls.brand.write({**BRAND, "in_use": False})
        cls.robot = cls.env.ref("base.partner_root")
        cls.company = cls.env.company
        cls.company.email_secondary_color = STOCK

    def _stored(self):
        """All that this module writes outside of its own table."""
        return {
            "files": self.env["ir.attachment"].sudo().search_count([("url", "=", SHEET)]),
            "assets": self.env["ir.asset"].with_context(active_test=False).search_count([("path", "=", SHEET)]),
            "robot": (self.robot.name, bytes(self.robot.image_1920.content)),
            "color": self.company.email_secondary_color.upper(),
        }

    def test_on_and_off_again(self):
        before = self._stored()
        self.assertEqual((before["files"], before["assets"], before["color"]), (0, 0, STOCK.upper()))
        self.brand.in_use = True
        during = self._stored()
        self.assertEqual((during["files"], during["assets"], during["robot"][0], during["color"]), (1, 1, "Juniper", "#2F6B4F"))
        self.assertNotEqual(during["robot"][1], before["robot"][1])
        self.brand.write({"main_color": "#114488", "assistant": "Moss"})
        self.assertEqual((self.robot.name, self.company.email_secondary_color, self._stored()["files"]), ("Moss", "#114488", 1))
        self.brand.in_use = False
        self.assertEqual(self._stored(), before)
        self.assertEqual(self.brand.assistant, "Moss", "what you typed is kept for the next time")

    def test_uninstall(self):
        before = self._stored()
        self.brand.in_use = True
        uninstall_hook(self.env)
        self.assertEqual(self._stored(), before)

    def test_a_company_with_its_own_color_keeps_it(self):
        other = self.env["res.company"].create({"name": "Fern & Co"})
        other.email_secondary_color = "#AA0000"
        self.brand.in_use = True
        self.assertEqual(other.email_secondary_color, "#AA0000")
        self.assertEqual(self.env["res.company"].create({"name": "Moss & Co"}).email_secondary_color, "#2f6b4f")
        self.brand.in_use = False
        self.assertEqual(other.email_secondary_color, "#AA0000")

    def test_a_company_that_chose_the_same_color_itself(self):
        """Exactly what was there comes back, also after another color for the brand, and after uninstalling."""
        same, purple, red = self.env["res.company"].create([{"name": "Fern & Co"}, {"name": "Moss & Co"}, {"name": "Clay & Co"}])
        same.email_secondary_color, purple.email_secondary_color = "#2F6B4F", "#875a7b"
        for off in (lambda: self.brand.write({"in_use": False}), lambda: uninstall_hook(self.env)):
            red.email_secondary_color = STOCK
            self.brand.write({"in_use": True, "main_color": "#2f6b4f"})
            self.assertEqual((same.email_secondary_color, purple.email_secondary_color), ("#2F6B4F", "#2f6b4f"))
            self.brand.main_color = "#114488"
            self.assertEqual((same.email_secondary_color, purple.email_secondary_color), ("#2F6B4F", "#114488"))
            red.email_secondary_color = "#AA0000"  # chosen while the brand is on
            off()
            self.assertEqual((same.email_secondary_color, purple.email_secondary_color, red.email_secondary_color), ("#2F6B4F", "#875a7b", "#AA0000"))
            self.assertFalse((same + purple + red).filtered("email_color_before"))

    def test_deleting_the_brand_switches_it_off(self):
        before = self._stored()
        self.brand.in_use = True
        self.brand.unlink()
        self.assertEqual(self._stored(), before)
        self.assertFalse(self.env["white.label"]._current())

    def test_stylesheets(self):
        """Odoo's own stylesheets, built with these colors: a light one, so that the text on it has to change too."""
        self.brand.write({"in_use": True, "main_color": "#ffcc00"})
        bundle = self.env["ir.qweb"]._get_asset_bundle("web.assets_web", js=False)
        sheet = bundle.css().raw.content.decode().lower()
        self.assertFalse(bundle.css_errors)
        button = re.search(r"\.btn-primary,[^{}]*{([^{}]*)}", sheet)[1]
        self.assertIn("--btn-bg: #ffcc00", button)
        self.assertIn("--btn-color: #1b1f24", button)

    def test_saving_without_a_change(self):
        """Saving any other setting saves these too. That must not throw away the stylesheets each time."""
        self.brand.write({"in_use": True, "logo": picture(), "icon": picture()})
        self.env.flush_all()
        version = self.env["white.label"]._current()["version"]
        settings = self.env["res.config.settings"].create({})
        settings.execute()
        self.env.flush_all()
        self.assertEqual(self.env["white.label"]._current()["version"], version)
        self.env["res.config.settings"].create({"brand_name": "Juniper Office"}).execute()
        self.assertEqual(self.env["white.label"]._current()["name"], "Juniper Office")

    def test_only_administrators(self):
        self.brand.in_use = True
        lena = new_test_user(self.env, "lena", groups="base.group_user", email="lena@juniperlane.example")
        with self.assertRaises(AccessError):
            self.brand.with_user(lena).write({"name": "Lena Desk"})
        with self.assertRaises(AccessError):
            self.brand.with_user(lena).read(["name"])
        self.assertEqual(self.env["white.label"].with_user(lena)._current()["name"], "Juniper Desk", "but everybody sees the brand")

    def test_wrong_entries(self):
        for values in ({"main_color": "green"}, {"accent_color": "#12"}, {"name": "<b>Desk</b>"}, {"assistant": "A\nB"}):
            with self.assertRaises(ValidationError):
                self.brand.write(values)
        self.brand.main_color = "2F6B4F"
        self.assertEqual(self.brand.main_color, "#2f6b4f")

    def test_help_address(self):
        for typed, link in (
            ("help@juniperlane.example", "mailto:help@juniperlane.example"), ("+1 555-0100", "tel:+15550100"), ("https://juniperlane.example/help", "https://juniperlane.example/help"),
            ("juniperlane.example/help", "https://juniperlane.example/help"), ("javascript:alert(1)", "https://javascript:alert(1)"), (False, ""),
        ):
            self.brand.support = typed
            self.assertEqual(self.brand._support_url(), link)

    def test_labels_and_empty_screens(self):
        self.brand.in_use = True
        choices = dict(self.env["res.users"].fields_get(["notification_type"])["notification_type"]["selection"])
        self.assertEqual(choices["inbox"], "In Juniper Desk")
        action = self.env["ir.actions.act_window"]._for_xml_id("base.action_partner_form")
        self.env.ref("base.action_partner_form").with_user(self.env.ref("base.user_admin")).help = "<p>Odoo as we know it</p>"
        changed = self.env["ir.actions.act_window"]._for_xml_id("base.action_partner_form")
        self.assertNotIn("Odoo", str(action["help"]) + str(action["name"]))
        self.assertIn("Odoo as we know it", str(changed["help"]), "changed by people: stays as it is")

    def test_the_maker_is_still_named(self):
        """The box under Settings > About, with the copyright of Odoo S.A. and the license. Not for us to change."""
        self.brand.in_use = True
        view = self.env["res.config.settings"].get_view(self.env.ref("base_setup.res_config_settings_view_form").id, "form")["arch"]
        self.assertIn('name="res_config_edition"', view)
        self.assertEqual(self.env.ref("base.module_base").author, "Odoo S.A.")
