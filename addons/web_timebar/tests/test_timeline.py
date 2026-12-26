from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from .. import uninstall_hook
from ..models import timebar
from .common import check_ends


@tagged("post_install", "-at_install")
class TestRead(TransactionCase):
    """What the page is told. Contacts have no timeline, but every table has two moments: when a record was made, and when it was changed."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.people = cls.env["res.partner"].create([{"name": name} for name in ("Dana Whitlock", "Owen Pryce", "Lena Marsh")])

    def read(self, rows, **more):
        return self.env["res.partner"].timebar_read([("id", "in", self.people.ids)], rows, {"display_name": {}}, "2027-03-01 00:00:00", "2027-04-01 00:00:00", **more)

    def test_says_how_many_there_are(self):
        """When there are more bars than are sent, the page has to know it."""
        self.assertEqual(self.read([])["count"], 3)
        with patch.object(timebar, "MANY", 2):
            found = self.read([])
        self.assertEqual((len(found["records"]), found["count"]), (2, 3))

    def test_a_row_says_when_it_is(self):
        rows = self.read(["id"], ends=["create_date", "write_date"])["groups"][0]
        self.assertEqual([row["when"] for row in rows], [[one.create_date, one.write_date] for one in self.people.browse([row["id"] for row in rows])])

    def test_rows_follow_the_search(self):
        """Every contact would have a row here, but somebody is looking for one."""
        with patch.object(type(self.people), "_timebar_everybody", lambda partners: self.people.ids):
            found = self.env["res.partner"].timebar_read([("id", "=", 0)], ["id"], {}, "2027-03-01", "2027-04-01", empty_rows=True, search=[("name", "=", "Owen Pryce")])
        self.assertEqual([row["name"] for row in found["groups"][0]], ["Owen Pryce"])


@tagged("post_install", "-at_install")
class TestChange(TransactionCase):
    """A change answers with what was there before, so that Undo doesn't have to trust what the page knew."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.herbs, cls.trees, cls.pots = cls.env["res.partner.category"].create([{"name": name} for name in ("Herbs", "Trees", "Pots")])
        cls.dana = cls.env["res.partner"].create({"name": "Dana Whitlock", "ref": "D1", "category_id": [(6, 0, (cls.herbs | cls.trees).ids)]})

    def test_undo_brings_back_everything_that_was_there(self):
        """From one row to another one she was in as well. The way back is both of them, not only the first."""
        before = self.dana.timebar_change({"category_id": [(3, self.herbs.id), (4, self.trees.id)]})
        self.assertEqual(self.dana.category_id, self.trees)
        self.dana.write(before)
        self.assertEqual(self.dana.category_id, self.herbs | self.trees)

    def test_what_is_filled_in_already_stays(self):
        with self.assertRaises(UserError):
            self.dana.timebar_change({"ref": "D2"}, empty=["ref"])
        self.assertEqual(self.dana.ref, "D1")
        self.dana.ref = False
        self.assertEqual(self.dana.timebar_change({"ref": "D2"}, empty=["ref"]), {"ref": False})
        self.assertEqual(self.dana.ref, "D2")

    def test_only_with_the_right_to_write(self):
        reader = new_test_user(self.env, "timebar_reader", groups="base.group_user")
        with self.assertRaises(AccessError):
            self.dana.with_user(reader).timebar_change({"ref": "D2"})

    def test_repairs(self):
        """Odoo makes a repair an hour long whenever its start changes. A pulled start may not do that."""
        if "maintenance.request" not in self.env:
            self.skipTest("Maintenance is not installed")
        repair = self.env["maintenance.request"].create({"name": "Pump", "schedule_date": "2027-03-08 15:00:00", "schedule_end": "2027-03-10 23:00:00"})
        check_ends(self, repair, "schedule_date", "schedule_end", "2027-03-05 15:00:00", "2027-03-12 23:00:00")


@tagged("post_install", "-at_install")
class TestLeaving(TransactionCase):
    """A timeline that goes takes its name out of the actions. Otherwise their pages would stay empty."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.view = cls.timeline("Contacts")
        cls.action = cls.env["ir.actions.act_window"].create({"name": "Contacts", "res_model": "res.partner", "view_mode": "list,timebar,form"})
        cls.env["ir.actions.act_window.view"].create({"act_window_id": cls.action.id, "view_mode": "timebar", "view_id": cls.view.id})

    @classmethod
    def timeline(cls, name):
        return cls.env["ir.ui.view"].create({"name": name, "model": "res.partner", "type": "timebar", "arch": '<timebar date_start="create_date" date_stop="write_date"/>'})

    def test_goes_with_the_view(self):
        self.assertIn([self.view.id, "timebar"], [list(one) for one in self.action.views])
        self.view.unlink()
        self.assertEqual(self.action.view_mode, "list,form")
        self.assertEqual([mode for _view, mode in self.action.views], ["list", "form"])

    def test_stays_while_there_is_another_one(self):
        self.timeline("Contacts, once more")
        self.view.unlink()
        self.assertEqual(self.action.view_mode, "list,timebar,form")

    def test_an_action_is_never_without_a_view(self):
        self.action.view_mode = "timebar"
        self.view.unlink()
        self.assertEqual(self.action.view_mode, "list,form")

    def test_hook_leaves_nothing_behind(self):
        """Also what no view belongs to any more, like after taking a package off with the first version."""
        old = self.env["ir.actions.act_window"].create({"name": "Tags", "res_model": "res.partner.category", "view_mode": "timebar,list"})
        uninstall_hook(self.env)
        self.assertEqual((old.view_mode, self.action.view_mode), ("list", "list,form"))
        self.assertFalse(self.env["ir.actions.act_window"].search_count([("view_mode", "like", "timebar")]))
