from odoo import models
from odoo.exceptions import AccessError, UserError
from odoo.sql_db import db_connect
from odoo.tests import JsonRpcException, tagged
from odoo.tools import mute_logger

from .common import ManagerCase, NoPhone

NAME = "manager.part.no_phone"


class Broken(models.AbstractModel):
    _module = None
    _name = "manager.part.broken"
    _inherit = ["manager.part"]
    _description = "A part with a mistake in it"
    _waits_in, _area, _urgent = "res.partner", "manager_page.area_that_isnt_there", 2

    def _title(self):
        return "Broken"

    def _waiting(self):
        return [("a_field_that_isnt_there", "=", 1)]


@tagged("post_install", "-at_install")
class TestPage(ManagerCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.add_part(NoPhone)
        cls.addClassCleanup(cls.remove_part, NAME)
        cls.rosa, cls.jonas = cls.env["res.partner"].create([{"name": "Rosa Field", "ref": "waits"}, {"name": "Jonas Webb", "ref": "waits"}])

    def test_number_and_a_few_rows(self):
        part = self.part("dana", "no_phone")
        self.assertEqual((part["title"], part["count"]), ("Contacts without a phone number", 2))
        self.assertEqual([row["title"] for row in part["rows"]], ["Rosa Field", "Jonas Webb"])
        self.assertEqual(part["rows"][0]["open"], ("res.partner", self.rosa.id))
        self.env["res.partner"].create([{"name": f"Contact {number}", "ref": "waits"} for number in range(10)])
        part = self.part("dana", "no_phone")
        self.assertEqual((part["count"], len(part["rows"])), (12, 4))
        self.assertEqual(self.env["res.partner"].search_count(part["all"]["domain"]), 12, "See all opens exactly these")

    def test_answer_and_undo(self):
        answer = self.press("dana", "no_phone", self.rosa, "fill", seen=self.row("dana", "no_phone", self.rosa)["seen"])
        self.assertEqual((answer["say"], answer["gone"], self.rosa.phone), ("Filled in", True, "555-0100"))
        self.assertEqual(self.part("dana", "no_phone")["count"], 1)
        self.assertEqual(self.rosa.write_uid, self.users["dana"], "Done with the rights and the name of whoever pressed it")
        self.assertIn("waits again", self.undo("dana", "no_phone", self.rosa, "fill", answer)["say"])
        self.assertEqual(self.part("dana", "no_phone")["count"], 2)

    def test_the_second_one_is_told_who_was_faster(self):
        self.press("owen", "no_phone", self.rosa, "fill")
        answer = self.press("dana", "no_phone", self.rosa, "fill")
        self.assertEqual((answer["gone"], answer["say"]), (True, "Owen Test was faster."))
        self.assertNotIn("undo", answer)
        self.assertEqual(self.rosa.comment.count("once"), 1, "Nothing was done twice")
        self.assertIn("answered already", self.press("owen", "no_phone", self.rosa, "fill")["say"])
        self.rosa.unlink()
        self.assertIn("isn't there any more", self.by("dana").answer(NAME, self.rosa.id, "fill")["say"])
        self.assertTrue(self.by("dana").people(NAME, self.rosa.id)["gone"])

    def test_two_at_the_same_moment(self):
        """Another connection holds the row, like somebody whose answer is just being saved."""
        there = self.env.ref("base.partner_admin")
        waits = [("id", "=", there.id)]
        self.patch(type(self.env[NAME]), "_waiting", lambda self: waits)
        with db_connect(self.env.cr.dbname).cursor() as other:
            other.execute("SELECT id FROM res_partner WHERE id = %s FOR UPDATE NOWAIT", [there.id])
            answer = self.by("dana").answer(NAME, there.id, "fill")
            other.rollback()
        self.assertIn("right now", answer["say"])
        self.assertNotEqual(there.phone, "555-0100")

    def test_nothing_else_than_what_they_have_read(self):
        seen = self.row("dana", "no_phone", self.rosa)["seen"]
        self.rosa.name = "Rosa Field and Sons"
        self.later(self.rosa)
        answer = self.press("dana", "no_phone", self.rosa, "fill", seen=seen)
        self.assertIn("changed since", answer["say"])
        self.assertFalse(answer.get("gone"))
        self.assertFalse(self.rosa.phone)
        self.assertTrue(self.press("dana", "no_phone", self.rosa, "fill", seen=self.row("dana", "no_phone", self.rosa)["seen"])["gone"])

    def test_no_undo_over_somebody_elses_change(self):
        answer = self.press("dana", "no_phone", self.rosa, "fill")
        self.rosa.with_user(self.users["owen"]).phone = "555-0177"
        self.later(self.rosa)
        with self.assertRaisesRegex(UserError, "Owen Test has changed it since"):
            self.undo("dana", "no_phone", self.rosa, "fill", answer)
        self.assertEqual(self.rosa.phone, "555-0177")
        with self.assertRaises(UserError):
            self.by("dana").undo(NAME, self.rosa.id, "fill")

    def test_what_comes_from_the_browser_is_checked(self):
        dana, lena = self.by("dana"), self.users["lena"]
        with self.assertRaisesRegex(UserError, "in a few words why"):
            dana.answer(NAME, self.rosa.id, "ask", "   ")
        for wrong in ("2026-03-01T07:59", "2026-03-01T18:01", "tomorrow", None):
            with self.assertRaises(UserError):
                dana.answer(NAME, self.rosa.id, "when", wrong)
        for wrong in (self.env.ref("base.public_user").id, 0, None, "1 OR 1=1"):
            with self.assertRaises(UserError):
                dana.answer(NAME, self.rosa.id, "who", wrong)
        for button in ("secret", "nothing", "", "undo_fill"):
            with self.assertRaises(UserError):
                dana.answer(NAME, self.rosa.id, button)
        for part in ("manager.part", "res.partner", "manager.page", "res.users", "nothing", ""):
            with self.assertRaises(UserError):
                dana.answer(part, self.rosa.id, "fill")
        self.assertFalse(self.rosa.phone)
        self.assertIn(lena.id, [person["id"] for person in dana.people(NAME, self.rosa.id)["people"]])
        dana.answer(NAME, self.rosa.id, "when", "2026-03-01T17:30")
        self.assertEqual(self.rosa.function, "2026-03-01 23:30:00", "The clock of whoever looks, not the one of the company or the server")

    def test_a_broken_part_leaves_the_others_alone(self):
        self.add_part(Broken)
        self.addCleanup(self.remove_part, Broken._name)
        with mute_logger("odoo.addons.manager_page.models.page"):
            parts = [part for area in self.by("dana").show()["areas"] for part in area["parts"]]
        broken = next(part for part in parts if part["name"] == "manager.part.broken")
        self.assertTrue(broken["broken"])
        self.assertEqual(next(part for part in parts if part["name"] == NAME)["count"], 2)
        self.assertTrue(self.press("dana", "no_phone", self.rosa, "fill")["gone"], "And the others can still be answered")

    def test_only_what_they_may_change(self):
        """A part shows up for whoever may change what is in it, and the page gives nobody a right."""
        self.patch(type(self.env[NAME]), "_may", lambda self: self.env.user.login == "dana-test")
        self.assertEqual(self.part("owen", "no_phone")["count"], 0)
        with self.assertRaisesRegex(UserError, "isn't on your page"):
            self.press("owen", "no_phone", self.rosa, "fill")
        with self.assertRaises(UserError):
            self.by("owen").people(NAME, self.rosa.id)

    # ------------------------------------------------------------ who looks after what
    def test_areas(self):
        customers = self.env.ref("manager_page.area_customers")
        area = next(area for area in self.by("dana").show()["areas"] if area["id"] == customers.id)
        self.assertTrue(area["mine"], "An area without a name belongs to all of them")
        customers.user_ids = self.users["owen"]
        self.env.ref("manager_page.area_team").user_ids = self.users["dana"]
        area = {who: next(area for area in self.by(who).show()["areas"] if area["id"] == customers.id) for who in ("dana", "owen", "alex")}
        self.assertEqual([area[who]["mine"] for who in ("dana", "owen")], [False, True])
        self.assertTrue(area["alex"]["mine"], "Alex was given nothing, so he looks after everything")
        self.assertEqual(area["dana"]["people"], ["Owen Test"])
        self.assertTrue(self.press("dana", "no_phone", self.rosa, "fill")["gone"], "It only sorts the page, and takes no rights away")
        self.users["owen"].group_ids -= self.env.ref("manager_page.group_manager")
        area = next(area for area in self.by("dana").show()["areas"] if area["id"] == customers.id)
        self.assertTrue(area["mine"], "Whoever has no page any more looks after nothing")

    def test_own_areas_come_first(self):
        areas = self.env["manager.area"].search([])
        areas[-1].user_ids = self.users["dana"]
        self.patch(type(self.env[NAME]), "_area", "manager_page.area_orders")
        self.env.invalidate_all()
        self.assertEqual(self.by("dana").show()["areas"][0]["name"], areas[-1].name)

    def test_only_the_settings_name_people(self):
        area = self.env.ref("manager_page.area_team")
        area.with_user(self.users["alex"]).user_ids = self.users["dana"]
        for who in ("dana", "owen", "lena"):
            with self.assertRaises(AccessError):
                area.with_user(self.users[who]).user_ids = self.users[who]
        with self.assertRaises(AccessError):
            area.with_user(self.users["lena"]).read(["user_ids"])
        areas, customers = self.env["manager.area"].with_user(self.users["alex"]), self.env.ref("manager_page.area_customers")
        with self.assertRaises(AccessError):
            areas.create({"name": "Mine"})
        self.assertIn(customers, areas.search([("in_use", "=", True)]))
        self.assertNotIn(customers, areas.search([("in_use", "=", False)]))

    # ------------------------------------------------------------ somebody who is no manager
    def every_call(self):
        row = (NAME, self.rosa.id)
        return [("show", ()), ("answer", (*row, "fill")), ("people", row), ("undo", (*row, "fill", "before", "x")),
                ("answer_many", (NAME, [[self.rosa.id, "x"]], "fill")), ("undo_many", (NAME, [[self.rosa.id, "before", "x"]], "fill"))]

    def test_no_page_without_the_right(self):
        for method, args in self.every_call():
            with self.assertRaises(AccessError):
                getattr(self.by("lena"), method)(*args)
        menu = self.env.ref("manager_page.menu_page")
        self.assertNotIn(menu.id, self.env["ir.ui.menu"].with_user(self.users["lena"])._visible_menu_ids())
        self.assertIn(menu.id, self.env["ir.ui.menu"].with_user(self.users["owen"])._visible_menu_ids())

    def test_the_settings_without_the_page(self):
        """Whoever has the settings names the people, also without having the page. Then the menu leads there and not to a closed door."""
        self.join("joan", "base.group_system")
        for who, opens in (("joan", "action_areas"), ("dana", "action_page"), ("alex", "action_page")):
            menus = self.env["ir.ui.menu"].with_user(self.users[who]).load_web_menus(False)
            menu = menus.get(self.env.ref("manager_page.menu_page").id, {})
            self.assertEqual(menu.get("actionID"), self.env.ref(f"manager_page.{opens}").id, who)

    @mute_logger("odoo.http")
    def test_nothing_over_the_web_either(self):
        def call(who, model, method, *args):
            self.env.flush_all()
            self.authenticate(f"{who}-test", f"{who}-test")
            return self.make_jsonrpc_request("/web/dataset/call_kw", {"model": model, "method": method, "args": args, "kwargs": {}})

        self.assertTrue(call("dana", "manager.page", "show")["areas"])
        for method, args in self.every_call():
            with self.assertRaises(JsonRpcException):
                call("lena", "manager.page", method, *args)
        with self.assertRaises(JsonRpcException):
            call("lena", "manager.area", "search_read", [], ["name", "user_ids"])
        for model, method, args in ((NAME, "_do_fill", ([], self.rosa.id, None)), (NAME, "_find", ([],)), (NAME, "_people", ([], self.rosa.id)),
                                    ("manager.day", "_load", ([],)), ("manager.page", "_show", ([], NAME)),
                                    ("manager.page", "_press", ([], NAME, self.rosa.id, "fill", None))):
            with self.assertRaises(JsonRpcException):
                call("dana", model, method, *args)
        self.assertFalse(self.rosa.phone)

    def test_every_open_method_asks_first(self):
        """What has no underscore in front can be called by everybody who has a login. Here that is only what checks the right in its first line."""
        base = set(dir(self.env["base"]))
        for name in ["manager.page", "manager.day", "manager.words", *self.env.registry.descendants(["manager.part"], "_inherit")]:
            open_ones = {method for method in set(dir(self.env[name])) - base if not method.startswith("_") and callable(getattr(self.env[name], method))}
            self.assertEqual(open_ones, {"show", "answer", "answer_many", "people", "undo", "undo_many"} if name == "manager.page" else set(), name)
