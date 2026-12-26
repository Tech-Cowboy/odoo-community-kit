from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.bridge_base.tests.company import check_companies
from odoo.addons.staff_bridge.models.enterprise import EnterpriseError

ACTION = 77


class Enterprise:
    """A stand-in for the server action in Enterprise: the same questions and answers, without a network. Contact 1 is Owen, 2 is Lena."""

    def __init__(self):
        start = fields.Datetime.now().replace(microsecond=0) + timedelta(days=9)
        self.points, self.asked, self.away = {1: 120, 2: 40}, [], False
        self.workshops = {number: {"number": number, "name": name, "start": str(start), "stop": str(start + timedelta(hours=2)), "place": "Greenhouse 2", "price": price, "left": left, "booked": []}
                          for number, name, price, left in ((5, "Terrariums", 100, 6), (6, "First aid", 30, 1), (7, "Open house", 10, None))}

    def book(self, contact, workshop):
        row = self.workshops.get(workshop)
        if contact not in self.points or not row:
            return "unknown" if row else "closed"
        if contact in row["booked"]:
            return "booked"
        if row["left"] == 0 or self.points[contact] < row["price"]:
            return "full" if row["left"] == 0 else "points"
        self.points[contact] -= row["price"]
        row["booked"].append(contact)
        if row["left"]:
            row["left"] -= 1
        return "booked"

    def __call__(self, _self, model, method, ids, context):
        assert (model, method, ids) == ("ir.actions.server", "run", [ACTION])
        asked = dict(context["staff_points"])
        self.asked.append(dict(asked))
        if self.away == "before":
            raise EnterpriseError("Enterprise did not answer")
        code = self.book(**asked) if asked.pop("do") == "book" else "look"
        if self.away == "after":
            raise EnterpriseError("Enterprise did not answer")
        return {"ok": code in ("booked", "look"), "code": code, "people": [{"contact": who, "points": points} for who, points in self.points.items()], "workshops": [dict(row) for row in self.workshops.values()]}


@tagged("post_install", "-at_install")
class TestPoints(TransactionCase):

    def setUp(self):
        super().setUp()
        self.there = there = Enterprise()
        self.startPatcher(patch.object(self.registry["staff.bridge.enterprise"], "_ask", lambda *args, **values: there(*args, **values)))
        self.env["ir.config_parameter"].set_int("bridge_points.action", ACTION)
        self.jobs, self.points = self.env["staff.bridge.job"], self.env["staff.points"]
        self.jobs.search([]).unlink()
        self.env["staff.workshop"].search([]).unlink()
        self.points.search([]).unlink()
        self.env["hr.employee"].search([("bridge_contact", ">", 0)]).with_context(from_bridge=True).write({"bridge_contact": 0})
        self.users = [new_test_user(self.env, f"{name}_points", groups="base.group_user") for name in ("owen", "lena")]
        self.owen, self.lena = self.env["hr.employee"].with_context(from_bridge=True).create(
            [{"name": user.login, "user_id": user.id, "bridge_contact": number} for number, user in enumerate(self.users, 1)])
        self.points._bridge_look()

    def of(self, person):
        return self.points.search([("employee_id", "=", person.id)]).points

    def workshop(self, number, user=None):
        found = self.env["staff.workshop"].search([("number", "=", number)])
        return found.with_user(user or self.users[0])

    def test_the_copy(self):
        self.assertEqual((self.of(self.owen), self.of(self.lena)), (120, 40))
        self.assertEqual(self.points._bridge_look(), "No change")
        self.assertFalse(self.workshop(7).limited)
        self.there.points[1] = 180
        del self.there.points[2], self.there.workshops[7]
        self.jobs._add_work("in", "points", 3)
        self.jobs.search([("kind", "=", "points")])._run()
        self.assertEqual((self.of(self.owen), self.of(self.lena)), (180, 0))
        self.assertFalse(self.workshop(7))

    def test_booking(self):
        shop = self.workshop(5)
        self.assertTrue(shop.can_book)
        answer = shop.action_book()
        self.assertIn("Points left: 20", answer["params"]["message"])
        self.assertEqual(self.there.asked[-1], {"do": "book", "contact": 1, "workshop": 5}, "No price and no balance is sent")
        shop.invalidate_recordset()
        self.assertEqual((self.of(self.owen), shop.left, shop.can_book, shop.why_not), (20, 5, False, "You're in"))
        shop.action_book()
        self.assertEqual((self.of(self.owen), self.there.workshops[5]["left"]), (20, 5), "Pressed twice, paid once")

    def test_a_no_from_enterprise(self):
        self.assertEqual(self.workshop(5, self.users[1]).why_not, "60 points short")
        self.assertIn("enough points", self.workshop(5, self.users[1]).action_book()["params"]["message"])
        self.there.book(2, 6)  # and our copy doesn't know it yet
        self.assertIn("last place", self.workshop(6).action_book()["params"]["message"])
        self.assertEqual((self.workshop(6).left, self.of(self.owen), self.of(self.lena)), (0, 120, 10))
        gone = self.workshop(7)
        del self.there.workshops[7]
        self.assertIn("can't be booked any more", gone.action_book()["params"]["message"])

    def test_a_lost_answer(self):
        self.there.away = "after"
        with self.assertRaises(UserError), self.cr.savepoint():
            self.workshop(5).action_book()
        self.assertEqual(self.of(self.owen), 120, "We don't know, so nothing changes here")
        self.there.away = False
        self.workshop(5).action_book()
        self.assertEqual((self.of(self.owen), self.there.points[1]), (20, 20))

    def test_who_may_see_what(self):
        self.assertEqual(self.points.with_user(self.users[0]).search([]).employee_id.id, self.owen.id)
        mine = self.points.with_user(self.users[0]).browse(self.points.with_user(self.users[0]).action_mine()["res_id"])
        self.workshop(5).action_book()
        mine.invalidate_recordset()
        self.assertEqual((mine.display_name, mine.mine, mine.going_ids.mapped("number"), sorted(mine.open_ids.mapped("number"))), ("My points", True, [5], [6, 7]))
        with self.assertRaises(AccessError):
            mine.points = 1000
        with self.assertRaises(AccessError):
            self.workshop(5).price = 1
        with self.assertRaises(AccessError):
            self.workshop(5).employee_ids.ids
        guest = new_test_user(self.env, "guest_points", groups="base.group_user")
        with self.assertRaises(UserError):
            self.points.with_user(guest).action_mine()
        self.assertFalse(self.workshop(6, guest).can_book)
        self.assertIn("no points yet", self.workshop(6, guest).action_book()["params"]["message"])

    def test_customers_do_not_get_through(self):
        customer, asked = new_test_user(self.env, "customer_points", groups="base.group_portal"), len(self.there.asked)
        with self.assertRaises(AccessError):
            self.workshop(5, customer).action_book()
        with self.assertRaises(AccessError):
            self.points.with_user(customer).action_mine()
        self.assertEqual(len(self.there.asked), asked, "Enterprise wasn't even asked")

    def test_another_company_sees_nothing(self):
        check_companies(self, self.points.search([("employee_id", "=", self.owen.id)]))

    def test_nor_the_workshops(self):
        check_companies(self, self.env["staff.workshop"].search([("number", "=", 5)]))

    def test_the_comparison(self):
        self.assertEqual(self.points._bridge_compare(), 0)
        self.there.points[1] = 90
        self.there.workshops[6]["price"] = 35
        self.points._bridge_compare()
        self.assertEqual(self.points._bridge_compare(), 2)
        waiting = self.jobs.search([("kind", "=", "points"), ("state", "=", "waiting")])
        self.assertEqual(len(waiting), 1)
        waiting._run()
        self.assertEqual((waiting.state, self.of(self.owen), self.workshop(6).price), ("done", 90, 35))
        self.env["ir.config_parameter"].set_int("bridge_points.action", 0)
        self.assertEqual(self.points._bridge_compare(), 0, "Not set up yet: the contacts still go on")
