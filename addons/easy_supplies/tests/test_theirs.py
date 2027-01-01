"""What isn't theirs stays as it is: the stock of another company, the prices and receipts of what is sold, and whole orders.

Owen is an ordinary employee and has no other rights at all. Dana has the tick, and nothing else. Both send what a browser can send."""
from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestTheirs(Nursery):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.rose = cls.supply("Rose", cls.bag, None, is_supply=False, price=4)

    def mixed(self):
        """The office ordered roses to sell and soil to use in one go, in Purchase."""
        order = self.env["purchase.order"].create({
            "partner_id": self.store.id,
            "order_line": [Command.create({"product_id": product.id, "product_qty": 10, "price_unit": 2}) for product in (self.rose, self.soil)]})
        order.button_confirm()
        return order

    # ---- another company ---------------------------------------------------------------------------------------------------------------------------

    def test_a_shelf_of_another_company(self):
        """Neither can somebody choose one, nor does a count go there if it was chosen some other way."""
        other = self.env["res.company"].create({"name": "Juniper Lane North"})
        theirs = self.env["stock.warehouse"].search([("company_id", "=", other.id)], limit=1).lot_stock_id
        customers = self.env.ref("stock.stock_location_customers")
        for place in (theirs, customers):
            with self.assertRaises((UserError, ValidationError)), self.cr.savepoint():
                self.soil.product_tmpl_id.with_user(self.dana).write({"supply_place_id": place.id})
        for place in (theirs, customers):
            self.env.flush_all()
            self.env.cr.execute(
                "UPDATE product_template SET supply_place_id = jsonb_build_object(%s, %s) WHERE id = %s", [str(self.env.company.id), place.id, self.soil.product_tmpl_id.id])
            self.env.invalidate_all()
            page = self.page.with_user(self.owen)
            page.supplies_page()
            page.supplies_count([{"supply": self.soil.id, "count": 3}])
            page.supplies_count([{"supply": self.gloves.id, "count": 1}])
            with self.assertRaises(UserError):
                page.supplies_count([{"supply": self.soil.id, "place": place.id, "count": 5}])
            self.assertFalse(self.env["stock.quant"].search([("product_id", "=", self.soil.id), ("location_id", "=", place.id)]))
            self.assertEqual(self.books(self.soil), 3)

    def test_taken_in_at_home(self):
        """What comes in never goes to a shelf of another company either."""
        other = self.env["res.company"].create({"name": "Juniper Lane North"})
        theirs = self.env["stock.warehouse"].search([("company_id", "=", other.id)], limit=1).lot_stock_id
        order = self.order(quantity=6)
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE product_template SET supply_place_id = jsonb_build_object(%s, %s) WHERE id = %s", [str(self.env.company.id), theirs.id, self.soil.product_tmpl_id.id])
        self.env.invalidate_all()
        self.here(order, 6)
        self.assertEqual((self.books(self.soil), self.books(self.soil, theirs)), (6, 0))

    # ---- prices of what is sold --------------------------------------------------------------------------------------------------------------------

    def test_prices_of_what_is_sold(self):
        """A price that Dana made for a supply can't be moved to a product that is sold."""
        prices = self.env["product.supplierinfo"].with_user(self.dana)
        hers = prices.create({"partner_id": self.store.id, "product_tmpl_id": self.soil.product_tmpl_id.id, "price": 1})
        hers.write({"price": 2})
        rose, soil, roses = self.rose.product_tmpl_id, self.soil.product_tmpl_id, self.rose.seller_ids
        attempts = (
            lambda: hers.write({"product_tmpl_id": rose.id}),
            lambda: hers.write({"product_id": self.rose.id}),
            lambda: prices.create({"partner_id": self.store.id, "product_tmpl_id": rose.id, "price": 1}),
            lambda: prices.create({"partner_id": self.store.id, "product_tmpl_id": soil.id, "product_id": self.rose.id, "price": 1}),
            lambda: prices.with_context(default_product_id=self.rose.id, default_product_tmpl_id=soil.id).create({"partner_id": self.store.id, "price": 1}),
            lambda: soil.with_user(self.dana).write({"seller_ids": [Command.link(roses.id)]}),
            lambda: soil.with_user(self.dana).write({"seller_ids": [Command.update(roses.id, {"price": 1})]}),
            lambda: self.soil.with_user(self.dana).write({"product_tmpl_id": rose.id, "active": False}),
            lambda: hers.with_user(self.owen).write({"price": 3}),
        )
        for number, attempt in enumerate(attempts):
            with self.subTest(number=number), self.assertRaises(AccessError), self.cr.savepoint():
                attempt()
                self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual((rose.seller_ids, roses.price, hers.product_tmpl_id, self.soil.product_tmpl_id), (roses, 4, soil, soil))

    def test_whoever_keeps_prices_anyway(self):
        """Nothing changes for people with rights in Purchase or for Odoo itself."""
        clerk = self.theo
        clerk.group_ids += self.env.ref("purchase.group_purchase_manager")
        self.soil.seller_ids.with_user(clerk).write({"product_tmpl_id": self.rose.product_tmpl_id.id})
        self.assertEqual(len(self.rose.seller_ids), 2)

    # ---- receipts of what is sold ------------------------------------------------------------------------------------------------------------------

    def test_a_receipt_that_somebody_works_on(self):
        """The clerk has noted three of ten roses and isn't done. Owen takes in the soil: the roses stay exactly as the clerk left them."""
        order = self.mixed()
        receipt, roses = order.picking_ids, order.order_line[0].move_ids
        roses.quantity, roses.picked = 3, True
        before = (receipt.name, receipt.state, roses.state, roses.product_uom_qty, roses.quantity, roses.picked)
        self.here(order, 4)
        self.assertEqual((self.books(self.rose), self.books(self.soil)), (0, 4))
        self.assertEqual(roses.picking_id, receipt)
        self.assertEqual((receipt.name, receipt.state, roses.state, roses.product_uom_qty, roses.quantity, roses.picked), before)
        self.assertEqual(self.row(self.soil)["coming"][0]["amount"], "6 bags")
        self.here(order, 6, who=self.theo)
        self.assertEqual((self.books(self.rose), self.books(self.soil), roses.quantity), (0, 10, 3))
        receipt.with_context(skip_backorder=True).button_validate()
        self.assertEqual((self.books(self.rose), order.receipt_status), (3, "partial"), "and the clerk goes on as before")

    def test_a_receipt_nobody_has_touched(self):
        order = self.mixed()
        self.here(order, 10)
        self.assertEqual((self.books(self.rose), self.books(self.soil)), (0, 10))
        self.assertEqual((order.order_line[0].move_ids.picking_id.state, order.order_line[0].move_ids.picked), ("assigned", False))
        self.assertEqual(len(order.picking_ids), 2)

    # ---- calling off -------------------------------------------------------------------------------------------------------------------------------

    def test_calling_off_an_order(self):
        """That nothing is coming, only whoever orders can say. And then the order is cancelled in Purchase as well."""
        order = self.order(quantity=4)
        line = {"line": order.order_line.id, "came": 0, "expected": 4}
        with self.assertRaises(AccessError):
            self.page.with_user(self.owen).supplies_here(order.id, [line], "never")
        self.assertEqual((order.state, order.picking_ids.state), ("purchase", "assigned"))
        self.page.with_user(self.dana).supplies_here(order.id, [line], "never")
        self.assertEqual((order.state, self.row(self.soil)["coming"]), ("cancel", []))

    def test_calling_off_a_part(self):
        """The soil came, but not all of it, and the rest never will: Owen can say that. But not that the gloves aren't coming."""
        self.gloves.seller_ids = [Command.create({"partner_id": self.store.id, "price": 8})]
        lines = [{"supply": product.id, "quantity": 5, "unit": product.uom_id.id} for product in (self.soil, self.gloves)]
        order = self.env["purchase.order"].browse(self.page.with_user(self.dana).supplies_order(self.store.id, lines)["id"])
        for none in (0, 0.0001):  # so little is nothing in Odoo's books
            with self.assertRaises(AccessError), self.cr.savepoint():
                self.here(order, 4, none, rest="never")
        self.assertEqual((self.books(self.soil), len(self.row(self.gloves)["coming"])), (0, 1))
        self.here(order, 4, 1, rest="never")
        self.assertEqual((self.books(self.soil), self.books(self.gloves), order.state), (4, 1, "purchase"))
        self.assertFalse(self.row(self.soil)["coming"] + self.row(self.gloves)["coming"])

    def test_calling_off_leaves_what_is_sold(self):
        order = self.mixed()
        self.page.with_user(self.dana).supplies_here(order.id, [{"line": order.order_line[1].id, "came": 0, "expected": 10}], "never")
        self.assertEqual((order.state, [move.state for move in order.order_line.move_ids]), ("purchase", ["assigned", "cancel"]))
