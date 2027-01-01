""""It's here": all of it, a part of it, or none."""
from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestReceive(Nursery):
    def test_onto_the_shelf(self):
        order = self.order(quantity=6)
        self.here(order, 6)
        self.assertEqual((self.books(self.soil, self.shed), order.receipt_status), (6, "full"))
        self.assertFalse(self.page.with_user(self.owen).supplies_page()["orders"])

    def test_a_poisoned_context_is_dropped(self):
        """The page does what the browser asks, never how the system does it. A context that would steer button_validate (and so cancel or
        finish an unrelated delivery) is thrown away at the door."""
        page = self.page.with_context(picking_ids_not_to_backorder=[1], default_state="x", skip_backorder=True)._safe()
        self.assertFalse({"picking_ids_not_to_backorder", "default_state", "skip_backorder"} & set(page.env.context))

        other = self.order(self.gloves, 6).picking_ids
        self.assertEqual(other.state, "assigned", "an unrelated delivery, still waiting")
        soil = self.order(self.soil, 6)
        lines = next(one for one in self.page.with_user(self.owen).supplies_page()["orders"] if one["id"] == soil.id)["lines"]
        self.page.with_user(self.owen).with_context(picking_ids_not_to_backorder=other.ids).supplies_here(
            soil.id, [{"line": line["id"], "came": 4, "expected": line["expected"]} for line in lines], "later")
        self.assertEqual(other.state, "assigned", "the unrelated delivery was not touched through the context")

    def test_in_two_parts(self):
        order = self.order(quantity=6)
        self.here(order, 4)
        self.assertEqual((self.books(self.soil), self.row(self.soil)["coming"][0]["amount"]), (4, "2 bags"))
        self.here(order, 2, who=self.theo)
        self.assertEqual((self.books(self.soil), order.order_line.qty_received, order.receipt_status), (6, 6, "full"))

    def test_the_rest_never_comes(self):
        order = self.order(quantity=6)
        self.here(order, 2.5, rest="never")
        self.assertEqual((self.books(self.soil), self.row(self.soil)["coming"]), (2.5, []))

    def test_more_than_ordered(self):
        self.here(self.order(quantity=6), 7)
        self.assertEqual(self.books(self.soil), 7)

    def test_not_twice(self):
        """Two people unload the van, and both press the button."""
        order = self.order(quantity=6)
        line = {"line": order.order_line.id, "came": 4, "expected": 6}
        self.page.with_user(self.owen).supplies_here(order.id, [line])
        with self.assertRaises(UserError):
            self.page.with_user(self.theo).supplies_here(order.id, [line])
        self.assertEqual(self.books(self.soil), 4)

    def test_several_things(self):
        """The soil came, the gloves didn't."""
        lines = [{"supply": product.id, "quantity": 5, "unit": product.uom_id.id} for product in (self.soil, self.gloves)]
        self.gloves.seller_ids = [Command.create({"partner_id": self.store.id, "price": 8})]
        order = self.env["purchase.order"].browse(self.page.with_user(self.dana).supplies_order(self.store.id, lines)["id"])
        self.here(order, 5, 0)
        self.assertEqual((self.books(self.soil), self.books(self.gloves), self.row(self.gloves)["state"]), (5, 0, "coming"))
        with self.assertRaises(UserError):
            self.here(order, 0)
        self.here(order, 0, rest="never", who=self.dana)
        self.assertFalse(self.row(self.gloves)["coming"])

    def test_other_things_on_the_order(self):
        """Somebody ordered roses to sell and soil in one go, in Purchase. The page only touches the soil."""
        rose = self.supply("Rose", self.bag, None, is_supply=False)
        order = self.env["purchase.order"].create({
            "partner_id": self.store.id,
            "order_line": [Command.create({"product_id": product.id, "product_qty": 3, "price_unit": 2}) for product in (rose, self.soil)]})
        order.button_confirm()
        self.assertNotIn("Rose", str(self.page.with_user(self.owen).supplies_page()))
        with self.assertRaises(UserError):
            self.page.with_user(self.owen).supplies_here(order.id, [{"line": order.order_line[0].id, "came": 3, "expected": 3}])
        self.here(order, 3)
        self.assertEqual((self.books(self.soil), self.books(rose), order.receipt_status), (3, 0, "partial"))
        self.assertEqual(order.picking_ids.filtered(lambda picking: picking.state == "assigned").move_ids.product_id, rose)

    def test_not_coming_leaves_the_others(self):
        rose = self.supply("Rose", self.bag, None, is_supply=False)
        order = self.env["purchase.order"].create({
            "partner_id": self.store.id,
            "order_line": [Command.create({"product_id": product.id, "product_qty": 3, "price_unit": 2}) for product in (rose, self.soil)]})
        order.button_confirm()
        self.page.with_user(self.dana).supplies_not_coming(order.id)
        self.assertEqual((order.state, order.order_line.move_ids.filtered(lambda move: move.state != "cancel").product_id), ("purchase", rose))

    def test_on_odoos_page(self):
        """Whoever takes it in in Inventory finds the shelf filled in already, and whoever asked hears about it."""
        self.page.with_user(self.owen).supplies_report(self.soil.id)
        order = self.order(quantity=6)
        order.picking_ids.button_validate()
        self.assertEqual(self.books(self.soil, self.shed), 6)
        self.assertEqual(self.heard(self.owen), ["Ordered: Potting soil", "It's here: Potting soil"])

    def test_a_room_for_what_comes_in(self):
        """Some warehouses take things in in one room first. Supplies go straight to their shelf."""
        self.env["stock.warehouse"].search([("company_id", "=", self.env.company.id)], limit=1).reception_steps = "two_steps"
        order = self.order(quantity=6)
        self.here(order, 4)
        self.here(order, 2)
        self.assertEqual(self.books(self.soil, self.shed), 6)
        left = self.env["stock.move"].search([("product_id", "=", self.soil.id), ("state", "not in", ("done", "cancel"))])
        self.assertFalse(left, "nothing is left to carry in Odoo")
