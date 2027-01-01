"""Counting: into Odoo's own books, with halves, and two people at the same shelf."""
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestCount(Nursery):
    def send(self, who, *counts):
        return self.page.with_user(who).supplies_count([
            {"supply": product.id, "place": place.id, "count": number, "was": was} for product, place, number, was in counts])

    def test_into_the_books(self):
        self.count(self.soil, 2.5)
        quant = self.env["stock.quant"].search([("product_id", "=", self.soil.id), ("location_id", "=", self.shed.id)])
        self.assertEqual(quant.quantity, 2.5)
        line = self.env["stock.move.line"].search([("product_id", "=", self.soil.id)])
        self.assertTrue(line.move_id.is_inventory)
        self.assertEqual((line.create_uid, line.state), (self.owen, "done"))

    def test_first_count_is_no_loss(self):
        """Forty were in the books from long ago. The first count says six: that says nothing about how long one lasts."""
        self.env["stock.quant"]._update_available_quantity(self.soil, self.shed, 40)
        self.count(self.soil, 6, ago=14)
        self.count(self.soil, 4)
        self.assertAlmostEqual(self.row(self.soil)["per_day"], 2 / 14, places=3)

    def test_still_right(self):
        """Nothing is missing, and that is worth knowing too."""
        self.count(self.soil, 4, ago=40)
        self.count(self.soil, 4)
        self.assertEqual(len(self.env["stock.move.line"].search([("product_id", "=", self.soil.id)])), 2)
        self.assertEqual((self.row(self.soil)["per_day"], self.row(self.soil)["state"]), (0, "enough"))

    def test_two_people(self):
        self.count(self.soil, 6, ago=9)
        self.count(self.gloves, 3, ago=9)
        self.send(self.theo, (self.soil, self.shed, 4, 6))
        answer = self.send(self.owen, (self.soil, self.shed, 5, 6), (self.gloves, self.shed, 2, 3))
        self.assertEqual((answer["saved"], self.books(self.soil), self.books(self.gloves)), (1, 4, 2), "the other shelf is saved all the same")
        clash = answer["clashes"][0]
        self.assertEqual((clash["who"], clash["amount"], clash["count"]), ("Theo Test", "4 bags", 5))
        self.send(self.owen, (self.soil, self.shed, 5, 4))
        self.assertEqual(self.books(self.soil), 5, "now he has seen it")

    def test_both_say_the_same(self):
        self.count(self.soil, 6, ago=9)
        self.send(self.theo, (self.soil, self.shed, 4, 6))
        self.assertEqual(self.send(self.owen, (self.soil, self.shed, 4, 6)), {"saved": 1, "clashes": []})

    def test_pressed_twice(self):
        self.count(self.soil, 6, ago=9)
        for _press in range(2):
            self.send(self.owen, (self.soil, self.shed, 4, 6))
        self.assertEqual(len(self.env["stock.move.line"].search([("product_id", "=", self.soil.id)])), 2)

    def test_two_places(self):
        self.count(self.soil, 6)
        self.count(self.soil, 1, place=self.office)
        self.assertEqual((self.books(self.soil, self.shed), self.books(self.soil, self.office)), (6, 1))
        self.assertEqual(self.row(self.soil)["amount"], "7 bags")

    def test_something_is_packed(self):
        """Odoo can have several records for one shelf. Together they are what was counted."""
        package = self.env["stock.package"].create({"name": "Crate"})
        self.env["stock.quant"]._update_available_quantity(self.soil, self.shed, 3, package_id=package)
        self.env["stock.quant"]._update_available_quantity(self.soil, self.shed, 4)
        for number in (5, 2, 9, 0):
            self.count(self.soil, number, who=self.owen if number % 2 else self.theo)
            self.assertEqual(self.books(self.soil), number)
            shelf = self.env["stock.quant"].search([("product_id", "=", self.soil.id), ("location_id", "=", self.shed.id)])
            self.assertGreaterEqual(min(shelf.mapped("quantity"), default=0), 0)

    def test_without_a_place(self):
        self.gloves.supply_place_id = False
        self.page.with_user(self.owen).supplies_count([{"supply": self.gloves.id, "count": 2}])
        self.assertEqual(self.books(self.gloves), 2)

    def test_nonsense(self):
        customers = self.env.ref("stock.stock_location_customers")
        far = self.env["stock.location"].create({"name": "Sales floor", "location_id": self.main.id})
        rose = self.supply("Rose", self.bag, self.shed, is_supply=False)
        for number in (-1, "many", None, float("nan"), float("inf"), 10**9):
            with self.assertRaises(UserError):
                self.send(self.owen, (self.soil, self.shed, number, None))
        for place in (customers, far):
            with self.assertRaises(UserError):
                self.send(self.owen, (self.soil, place, 1, None))
        self.assertEqual(self.send(self.owen, (rose, self.shed, 1, None))["saved"], 0)
        self.assertEqual(self.books(rose), 0)

    def test_only_whoever_orders(self):
        self.env["ir.config_parameter"].set_bool("easy_supplies.everybody", False)
        with self.assertRaises(UserError):
            self.count(self.soil, 2)
        self.count(self.soil, 2, who=self.dana)
        self.assertEqual(self.books(self.soil), 2)
