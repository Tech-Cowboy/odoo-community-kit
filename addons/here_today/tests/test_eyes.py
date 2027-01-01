"""Who may see what."""
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

from .common import HereMixin


@tagged("post_install", "-at_install")
class TestEyes(HereMixin, TransactionCase):

    def setUp(self):
        super().setUp()
        self.work(self.owen, "07:55")
        self.work(self.theo, "17:00", day="2026-10-13")  # forgot to clock out
        self.work(self.dana, "06:00", "08:20")
        self.owen.attendance_manager_id = self.priya_user

    def has_menu(self, user):
        menus = self.env["ir.ui.menu"].with_user(user).load_menus(False)
        return self.env.ref("here_today.menu_root").id in menus

    def test_only_managers(self):
        """The way it is after installing."""
        with self.assertRaises(AccessError):
            self.page("09:00", self.owen_user)
        self.assertFalse(self.has_menu(self.owen_user), "and no tile that leads nowhere")
        self.assertTrue(self.has_menu(self.dana_user))
        self.assertTrue(self.has_menu(self.priya_user))
        self.assertEqual(self.states("09:00"), {"Owen": "here", "Theo": "long", "Dana": "gone", "Lena": "late", "Priya": "late"})
        self.assertEqual(self.states("09:00", self.priya_user), {"Owen": "here", "Priya": "late"}, "her own people, and herself")

    def test_everybody(self):
        """They see who is here. Not since when, not who is late, and not that somebody forgot the clock."""
        self.company.here_everybody = True
        self.assertTrue(self.has_menu(self.owen_user), "at once, not only after a restart")
        self.assertEqual(self.states("09:00", self.owen_user), {"Owen": "here", "Theo": "gone", "Dana": "gone", "Lena": "expected", "Priya": "expected"})
        page = self.page("09:00", self.owen_user)
        for one in page["people"]:
            if one["id"] == self.owen.id:
                self.assertTrue(one["since"], "their own time is theirs to know")
            else:
                self.assertEqual(set(one), {"id", "name", "state"})
        self.assertFalse(page["wall"] or page["boss"])
        # An approver: times for their own people, not for the others.
        rows = {one["name"].split()[0]: set(one) for one in self.page("09:00", self.priya_user)["people"]}
        self.assertIn("since", rows["Owen"])
        self.assertEqual(rows["Dana"], {"id", "name", "state"})
        self.company.here_everybody = False
        self.assertFalse(self.has_menu(self.owen_user))

    def test_a_tile_for_several_companies(self):
        """Odoo keeps the same menus for all of them. So it's there as soon as one of them shows the page to everybody."""
        other = self.env["res.company"].create({"name": "Another one", "here_everybody": True})
        self.assertFalse(self.has_menu(self.owen_user))
        self.owen_user.company_ids += other
        self.assertTrue(self.has_menu(self.owen_user))
        with self.assertRaises(AccessError):
            self.page("09:00", self.owen_user)  # this one still doesn't

    def test_from_outside(self):
        self.company.here_everybody = True
        portal = new_test_user(self.env, "customer", "base.group_portal", company_id=self.company.id)
        with self.assertRaises(AccessError):
            self.page("09:00", portal)

    def test_another_company(self):
        other = self.env["res.company"].create({"name": "Another one"})
        self.env["hr.employee"].create({"name": "Somebody Else", "company_id": other.id})
        self.assertNotIn("Somebody", self.states("09:00"))
        with self.assertRaises(AccessError):
            self.env["here.today"].with_user(self.dana_user).with_context(allowed_company_ids=other.ids).load()

    def test_the_wall_is_for_managers(self):
        for user in (self.owen_user, self.priya_user):
            for change in ("", "new", "off"):
                with self.assertRaises(AccessError):
                    self.env["here.today"].with_user(user).wall(change)
        self.assertEqual(self.env["here.today"].with_user(self.dana_user).wall(), "", "not before somebody wants it")
        first = self.env["here.today"].with_user(self.dana_user).wall("new")
        self.assertGreater(len(first), len("/here/") + 30)
        self.assertEqual(self.env["here.today"].with_user(self.dana_user).wall(), first)
        self.assertNotEqual(self.env["here.today"].with_user(self.dana_user).wall("new"), first)
        with self.assertRaises(AccessError):
            self.company.with_user(self.dana_user).read(["here_key"])
        self.assertEqual(self.env["here.today"].with_user(self.dana_user).wall("off"), "")
        self.assertFalse(self.company.here_key)

    def test_numbers_that_make_no_sense(self):
        for number in (-1, 241):
            with self.assertRaises(ValidationError):
                self.company.here_late = number
