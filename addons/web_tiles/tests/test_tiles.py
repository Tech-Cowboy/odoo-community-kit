from datetime import timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestTiles(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ann = new_test_user(cls.env, "tiles_ann", groups="base.group_user,base.group_partner_manager")
        cls.bob = new_test_user(cls.env, "tiles_bob", groups="base.group_user")
        # An app that the home screen has never heard of, made by hand and only for Ann.
        cls.page = cls.env["ir.actions.act_window"].create({"name": "Growers", "res_model": "res.partner", "view_mode": "list,form"})
        cls.app = cls._menu("Growers", action=cls.page, group_ids=[(4, cls.env.ref("base.group_partner_manager").id)])
        cls.env["res.partner"].create([{"name": name} for name in ("Zinnia Hollow Farm", "Farm at Zinnia Hollow", "Bluezinnia Hollow", "Zinnia Road")])

    @classmethod
    def _menu(cls, name, action=None, **values):
        return cls.env["ir.ui.menu"].create({"name": name, "action": action and f"{action._name},{action.id}", **values})

    def find(self, user, text):
        return self.env["web.tiles"].with_user(user).find(text)

    def add(self, method, extra):
        """Adds to one of the two lists, the way another module does it."""
        Tiles = self.registry["web.tiles"]
        before = getattr(Tiles, method)
        self.startPatcher(patch.object(Tiles, method, lambda self: extra(before(self))))

    # ---- the search ------------------------------------------------------------------------------------------------------------------

    def test_every_word_counts(self):
        names = [one["name"] for one in self.find(self.ann, "zinnia hol") if one["model"] == "res.partner"]
        self.assertEqual(set(names[:2]), {"Zinnia Hollow Farm", "Farm at Zinnia Hollow"}, "words that begin with what was typed come first")
        self.assertEqual(names[2:], ["Bluezinnia Hollow"])

    def test_only_with_an_app(self):
        """A record is found where somebody has an app to open it with, and says which app that is."""
        found = self.find(self.ann, "zinnia road")
        self.assertEqual([one["name"] for one in found], ["Zinnia Road"])
        self.assertEqual(self.env["ir.ui.menu"].with_user(self.ann).load_menus(False)[self._id(found[0]["app"])]["name"], self._app_of("res.partner"))
        self.env["ir.ui.menu"].search([("action", "in", self._pages("res.partner"))]).group_ids = self.env.ref("base.group_system")
        self.assertFalse(self.find(self.ann, "zinnia road"))

    def test_which_app(self):
        """Two apps show the same: the one that shows it earlier counts, and then the one that comes first."""
        page = self.env["ir.actions.act_window"].create({"name": "Pots", "res_model": "res.currency.rate", "view_mode": "list,form"})
        other = self.env["ir.actions.act_window"].create({"name": "Other", "res_model": "res.lang", "view_mode": "list,form"})
        deep = self._menu("Deep", action=other, sequence=-3)
        self._menu("Pots inside", action=page, parent_id=deep.id)
        first, _second = self._menu("First", action=page, sequence=-2), self._menu("Second", action=page, sequence=-1)
        self.assertEqual(self.env["web.tiles"]._apps_of(["res.currency.rate"]), {"res.currency.rate": str(first.id)})

    def _pages(self, model):
        return [f"ir.actions.act_window,{action.id}" for action in self.env["ir.actions.act_window"].search([("res_model", "=", model)])]

    def _app_of(self, model):
        return self.env["ir.ui.menu"].browse(self._id(self.env["web.tiles"].with_user(self.ann)._apps_of([model])[model])).name

    def _id(self, name):
        return int(name) if name.isdigit() else self.env.ref(name).id

    def test_not_much_at_once(self):
        self.env["res.partner"].create([{"name": f"Quince {number}"} for number in range(9)])
        self.assertEqual(len(self.find(self.ann, "quince")), 5)
        self.assertFalse(self.find(self.ann, "q"), "one letter finds everything and nothing")
        self.assertFalse(self.find(self.ann, "  "))

    def test_nothing_for_customers(self):
        portal = new_test_user(self.env, "tiles_portal", groups="base.group_portal")
        self.assertFalse(self.find(portal, "zinnia"))
        self.assertFalse(self.env["web.tiles"].with_user(portal).load())

    def test_another_kind(self):
        """The lines from docs/home-screen.md: another module adds a kind of record."""
        self.assertFalse([one for one in self.find(self.env.ref("base.user_admin"), "zinnia farms") if one["kind"] == "Companies"])
        self.env["res.company"].create({"name": "Zinnia Farms"})
        self._menu("Farms", action=self.env["ir.actions.act_window"].create({"name": "Farms", "res_model": "res.company", "view_mode": "list,form"}))
        self.add("_kinds", lambda kinds: {**kinds, "res.company": "Companies"})
        self.assertIn("Companies", [one["kind"] for one in self.find(self.env.ref("base.user_admin"), "zinnia farms")])

    # ---- the numbers -----------------------------------------------------------------------------------------------------------------

    def test_numbers_are_added_up(self):
        self.add("_waiting", lambda waiting: [
            ("nursery.menu", 2, "to water"), ("nursery.menu", 1, "to water"), ("nursery.menu", 4, "due"), ("shop.menu", 0, "due")])
        self.assertEqual(self.env["web.tiles"].load(), {"nursery.menu": [[3, "to water"], [4, "due"]]})

    def test_activities(self):
        if "mail.activity" not in self.env:
            self.skipTest("needs Discuss")
        today = fields.Date.context_today(self.env["web.tiles"].with_user(self.ann))
        partners = self.env["res.partner"].search([("name", "ilike", "zinnia")])
        app = self.env["web.tiles"].with_user(self.ann)._apps_of(["res.partner"])["res.partner"]
        for partner, user, days in zip(partners, (self.ann, self.ann, self.ann, self.bob), (-3, 0, 1, 0)):
            partner.activity_schedule("mail.mail_activity_data_todo", today + timedelta(days=days), user_id=user.id)
        # Two for the same contact are one contact to look at.
        partners[0].activity_schedule("mail.mail_activity_data_todo", today, user_id=self.ann.id)
        self.assertEqual(self.env["web.tiles"].with_user(self.ann).load(), {app: [[2, "due"]]}, "today and before, and only one's own")

    def test_tasks(self):
        if "project.task" not in self.env:
            self.skipTest("needs Project")
        self.ann.group_ids += self.env.ref("project.group_project_user")
        end = self.env["web.tiles"].with_user(self.ann)._end_of_today()
        project = self.env["project.project"].create({"name": "Greenhouse", "privacy_visibility": "employees"})
        task = {"user_ids": [(6, 0, self.ann.ids)], "project_id": project.id}
        self.env["project.task"].create([
            {**task, "name": "Late", "date_deadline": end - timedelta(days=4)},
            {**task, "name": "Tonight", "date_deadline": end - timedelta(minutes=1)},
            {**task, "name": "Tomorrow", "date_deadline": end + timedelta(minutes=1)},
            {**task, "name": "Done", "date_deadline": end - timedelta(hours=1), "state": "1_done"},
            {**task, "name": "Not mine", "date_deadline": end - timedelta(hours=1), "user_ids": [(6, 0, self.bob.ids)]},
            {**task, "name": "Any day"},
        ])
        self.assertEqual(self.env["web.tiles"].with_user(self.ann).load().get("project.menu_main_pm"), [[2, "due"]])

    @freeze_time("2027-03-02 03:30:00")
    def test_the_day_ends_where_somebody_is(self):
        for zone, end in {"America/Chicago": "2027-03-02 06:00:00", "Europe/Berlin": "2027-03-02 23:00:00"}.items():
            self.ann.tz = zone
            self.assertEqual(str(self.env["web.tiles"].with_user(self.ann)._end_of_today()), end, zone)

    # ---- one's own settings ----------------------------------------------------------------------------------------------------------

    def test_everybody_has_their_own(self):
        self.assertTrue(self.ann.tiles_home, "it is on from the start")
        self.ann.with_user(self.ann).tiles_home = False
        self.assertFalse(self.ann.res_users_settings_id.tiles_home)
        self.assertTrue(self.bob.tiles_home)
        with self.assertRaises(AccessError):
            self.bob.with_user(self.ann).tiles_home = False

    def test_own_order(self):
        settings = self.env["res.users.settings"]._find_or_create_for_user(self.ann).with_user(self.ann)
        settings.set_res_users_settings({"tiles_order": "contacts.menu_contacts,base.menu_administration"})
        self.assertEqual(settings._res_users_settings_format()["tiles_order"], "contacts.menu_contacts,base.menu_administration")
