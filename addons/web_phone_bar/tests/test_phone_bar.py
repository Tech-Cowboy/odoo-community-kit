from odoo.exceptions import AccessError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged

from ..models import res_company


class Places:
    """Five apps and a page, all made by hand. One of the apps is only for managers."""

    def make_places(self):
        self.ann = new_test_user(self.env, "bar_ann", password="bar_ann", groups="base.group_user")
        action = self.env["ir.actions.act_window"].create({"name": "Page", "res_model": "res.partner", "view_mode": "list,form"})
        self.plants, self.orders, self.vans, self.shop, self.office = self.env["ir.ui.menu"].create([
            {"name": name, "sequence": -100 + number, "action": f"ir.actions.act_window,{action.id}"}
            for number, name in enumerate(["Plants", "Orders", "Vans", "Shop", "Office"])])
        self.office.group_ids = self.env.ref("base.group_system")
        self.late = self.env["ir.ui.menu"].create({"name": "Late", "parent_id": self.orders.id, "action": f"ir.actions.act_window,{action.id}"})
        self.company = self.env.company
        self.patch(res_company, "USUAL", [])  # so that it doesn't matter here which of Odoo's apps are installed

    def places(self, user=None, **chosen):
        self.company.write({f"phone_bar_{place[1:]}_id": menu.id for place, menu in chosen.items()})
        return self.env["ir.ui.menu"].browse(self.company.with_user(user or self.ann)._phone_bar_places()[:4]).mapped("name")


@tagged("post_install", "-at_install")
class TestPhoneBar(Places, TransactionCase):
    def setUp(self):
        super().setUp()
        self.make_places()

    def test_nothing_chosen(self):
        self.assertEqual(self.places(), ["Plants", "Orders", "Vans", "Shop"], "the first apps, in Odoo's order")

    def test_chosen(self):
        self.assertEqual(self.places(p2=self.late), ["Plants", "Late", "Vans", "Shop"], "only the place that was chosen changes")
        self.assertEqual(self.places(p1=self.shop), ["Shop", "Late", "Vans", "Plants"], "and one that is on the bar already changes places")

    def test_only_what_somebody_may_see(self):
        self.assertEqual(self.places(p1=self.office), ["Plants", "Orders", "Vans", "Shop"])
        self.assertEqual(self.places(self.env.ref("base.user_admin"))[0], "Office")

    def test_not_more_as_superuser(self):
        """The session is built with more rights than somebody has. The bar must not show more for that, and neither may Odoo's menu."""
        action = self.env["ir.actions.act_window"].create({"name": "Jobs", "res_model": "ir.cron", "view_mode": "list,form"})
        jobs = self.env["ir.ui.menu"].create({"name": "Jobs", "sequence": -200, "action": f"ir.actions.act_window,{action.id}"})
        self.assertNotIn(jobs.id, self.company.with_user(self.ann).sudo()._phone_bar_places())
        self.assertNotIn(jobs.id, self.env["ir.ui.menu"].with_user(self.ann).load_menus(False))

    def test_never_twice(self):
        self.assertEqual(self.places(p1=self.vans, p2=self.vans), ["Vans", "Orders", "Plants", "Shop"])

    def test_the_usual_ones_first(self):
        settings = self.env.ref("base.menu_administration")
        self.assertNotIn(settings.id, self.company._phone_bar_places()[:4], "Settings comes last")
        self.patch(res_company, "USUAL", ["not_installed.menu", "base.menu_administration"])
        self.assertEqual(self.company._phone_bar_places()[0], settings.id)

    def test_app_taken_off(self):
        self.places(p2=self.shop)
        self.shop.unlink()
        self.assertFalse(self.company.phone_bar_2_id)
        self.assertEqual(self.places(), ["Plants", "Orders", "Vans"] + self.places()[3:])

    def test_settings_page(self):
        settings = self.env["res.config.settings"].create({"phone_bar_2_id": self.vans.id})
        self.assertEqual([settings[f"phone_bar_{place}_free"] for place in (1, 3)], ["Plants", "Orders"], "an empty place says what is there now")
        settings.execute()
        self.assertEqual(self.company.phone_bar_2_id, self.vans)

    def test_what_can_be_chosen(self):
        """On the settings page the apps come before their pages, and nothing is offered that isn't in the menu."""
        page = {"parent_id": self.plants.id, "action": f"ir.actions.act_window,{self.plants.action.id}"}
        self.env["ir.ui.menu"].create([
            {**page, "name": "Plants by Room"}, {**page, "name": "Plants of Nobody", "group_ids": self.env["res.groups"].create({"name": "Nobody"}).ids},
            {"name": "Plants Folder", "parent_id": self.plants.id}])
        self.plants.sequence = 1000  # in Odoo's own order it would come after its pages now
        admin = self.env.ref("base.user_admin")
        domain = self.env["res.config.settings"].with_user(admin).fields_get(["phone_bar_1_id"])["phone_bar_1_id"]["domain"]
        found = self.env["ir.ui.menu"].with_user(admin).with_context(apps_first=True).name_search("Plants", domain)
        self.assertEqual([name for _number, name in found], ["Plants", "Plants/Plants by Room"])
        self.assertEqual(self.env["ir.ui.menu"].with_context(apps_first=True).name_search("Plants", limit=1), [(self.plants.id, "Plants")])

    def test_everybody_has_their_own(self):
        self.assertTrue(self.ann.phone_bar, "it is on from the start")
        self.ann.with_user(self.ann).phone_bar = False
        self.assertFalse(self.ann.res_users_settings_id.phone_bar)
        with self.assertRaises(AccessError):
            self.env.ref("base.user_admin").with_user(self.ann).phone_bar = False
        with self.assertRaises(AccessError):
            self.company.with_user(self.ann).phone_bar_1_id = self.vans


@tagged("post_install", "-at_install")
class TestPhoneBarPage(Places, HttpCase):
    def test_browser_gets_them(self):
        """With the page itself, for each company of this person."""
        self.make_places()
        self.company.phone_bar_1_id = self.vans
        second = self.env["res.company"].create({"name": "Second Garden", "phone_bar_1_id": self.shop.id})
        self.ann.company_ids += second
        self.authenticate("bar_ann", "bar_ann")
        places = self.make_jsonrpc_request("/web/session/get_session_info")["phone_bar"]
        self.assertEqual([places[str(company.id)][0] for company in (self.company, second)], [self.vans.id, self.shop.id])
