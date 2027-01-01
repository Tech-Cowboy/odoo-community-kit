"""What is proposed, and what "Ordered" writes into Odoo."""
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestOrder(Nursery):
    def test_enough_until_next_time(self):
        """One bag lasts two days. Two weeks until the next order, three days until it's here, a week to spare: 24 days are 12 bags, and 2 are left."""
        self.count(self.soil, 9, ago=14)
        self.count(self.soil, 2)
        self.assertEqual(self.row(self.soil)["buy"]["quantity"], 10)
        self.page.with_user(self.dana).supplies_rhythm(self.store.id, every=28, lead=1)
        self.assertEqual(self.row(self.soil)["buy"]["quantity"], 16)

    def test_whole_pallets(self):
        """The store sells soil by the pallet, the shelf counts bags."""
        self.soil.seller_ids.write({"uom_id": self.pallet.id, "price": 60})
        self.count(self.soil, 9, ago=14)
        self.count(self.soil, 2)
        buy = self.row(self.soil)["buy"]
        self.assertEqual((buy["quantity"], buy["inside"], buy["units"]), (2, 6, "Pallet of 6"))
        order = self.order(quantity=2)
        self.assertEqual((order.order_line.uom_id, order.order_line.product_uom_qty, order.amount_untaxed), (self.pallet, 12, 120))
        self.assertEqual(self.row(self.soil)["coming"][0]["amount"], "12 bags")
        self.here(order, 1.5)
        self.assertEqual(self.books(self.soil), 11)

    def test_nobody_knows_how_long(self):
        self.assertEqual(self.row(self.gloves)["buy"]["quantity"], 1)
        self.order(self.gloves, 3)
        self.assertEqual(self.row(self.gloves)["buy"]["quantity"], 3, "as many as last time")

    def test_a_real_order(self):
        self.count(self.soil, 0)
        mails = self.env["mail.mail"].search_count([])
        order = self.order(quantity=4, price=11.75)
        self.assertEqual((order.state, order.user_id, order.partner_id, order.amount_untaxed), ("purchase", self.dana, self.store, 47))
        page = self.page.with_user(self.dana)
        self.assertEqual(page._day_of(order.date_planned), page._today() + timedelta(days=3), "the store needs three days")
        self.assertEqual(self.soil.seller_ids.price, 11.75, "the next order knows the new price")
        self.assertEqual((self.env["mail.mail"].search_count([]), order.receipt_reminder_email), (mails, False), "nothing goes to the store")
        self.assertNotIn(self.store, order.message_partner_ids)
        self.assertEqual(self.row(self.soil)["state"], "coming")

    def test_not_twice(self):
        """The page of the second one still shows it as not ordered."""
        order = self.order()
        with self.assertRaisesRegex(UserError, "Dana Test has just ordered “Potting soil”"):
            self.order()
        self.order(known=order.order_line.ids)  # she knows, and wants more
        self.assertEqual(len(self.row(self.soil)["coming"]), 2)

    def test_draft_in_purchase(self):
        """A draft is not an order yet, but whoever orders should know about it."""
        draft = self.env["purchase.order"].create({"partner_id": self.store.id, "order_line": [Command.create({"product_id": self.soil.id, "product_qty": 5})]})
        self.assertFalse(self.row(self.soil)["coming"])
        self.assertEqual(self.row(self.soil)["buy"]["drafts"][0]["name"], draft.name)
        self.page.with_user(self.owen).supplies_report(self.soil.id)
        draft.button_confirm()
        self.assertEqual(self.row(self.soil)["state"], "coming", "ordered in Purchase counts just the same")
        self.assertEqual(self.heard(self.owen), ["Ordered: Potting soil"])

    def test_a_new_store(self):
        order = self.order(self.gloves, 2, store=False, store_name="Corner Hardware", price=9)
        self.assertEqual((order.partner_id.name, order.amount_untaxed), ("Corner Hardware", 18))
        buy = self.row(self.gloves)["buy"]
        self.assertEqual((buy["store_name"], buy["price"]), ("Corner Hardware", 9), "from now on it knows where to get them")
        self.order(self.supply("Tape", self.box, self.office), 1, store=False, store_name="corner hardware")
        self.assertEqual(self.env["res.partner"].search_count([("name", "=ilike", "corner hardware")]), 1)
        with self.assertRaises(UserError):
            self.order(self.supply("Twine", self.box, self.office), 1, store=False)
        percent = self.order(self.supply("Tags", self.box, self.office), 1, store=False, store_name="C%e")
        self.assertEqual(percent.partner_id.name, "C%e", "a percent sign in a name doesn't mean any other store")

    # ---- at another store ----------------------------------------------------------------------------------------------------------------------

    def elsewhere(self, product, store):
        """Somebody chose another store on the page, changed nothing else, and ordered. What the page showed, and the line in Odoo."""
        buy = self.row(product, store=store)["buy"]
        order = self.order(product, buy["quantity"], store=store.get("id"), store_name=store.get("name"), unit=buy["unit_id"], price=buy["price"], typed=False)
        return buy, order.order_line

    def test_another_store_without_a_price(self):
        """Nobody knows what soil costs there: the page doesn't show the price of the usual store, and no price of 0 is kept for the next time."""
        hardware = self.env["res.partner"].with_company(self.env.company).create({"name": "Corner Hardware", "supply_every": 30, "supply_lead": 2})
        buy, line = self.elsewhere(self.soil, {"id": hardware.id})
        self.assertEqual((buy["store"], buy["price"], buy["every"], buy["lead"]), (hardware.id, 0, 30, 2), "the days of that store as well")
        self.assertEqual((line.price_unit, line.partner_id), (0, hardware))
        self.assertNotIn("buy", self.row(self.soil, who=self.owen, store={"id": hardware.id}), "Owen gets no price that way either")
        self.assertEqual(self.soil.seller_ids.mapped("partner_id"), self.store)
        self.assertEqual((self.row(self.soil)["buy"]["store"], self.row(self.soil)["buy"]["price"]), (self.store.id, 12.5))

    def test_another_store_with_its_own_price(self):
        """It has one, and that is the one on the page and on the order."""
        hardware = self.env["res.partner"].create({"name": "Corner Hardware"})
        self.soil.seller_ids = [Command.create({"partner_id": hardware.id, "price": 60, "uom_id": self.pallet.id, "delay": 6, "sequence": 9})]
        self.count(self.soil, 9, ago=14)
        self.count(self.soil, 2)
        buy, line = self.elsewhere(self.soil, {"id": hardware.id})
        self.assertEqual((buy["price"], buy["units"], buy["quantity"], buy["lead"]), (60, "Pallet of 6", 2, 6))
        self.assertEqual((line.price_unit, line.uom_id, line.product_qty), (60, self.pallet, 2))

    def test_by_the_case_only_at_one_store(self):
        """The usual store sells pallets. Everywhere else it is bags, and so many that it lasts just as long."""
        self.soil.seller_ids.write({"uom_id": self.pallet.id, "price": 60})
        self.count(self.soil, 9, ago=14)
        self.count(self.soil, 2)
        buy, line = self.elsewhere(self.soil, {"name": "Nursery World"})
        self.assertEqual((buy["store"], buy["price"], buy["units"], buy["quantity"]), (False, 0, "bags", 9), "a day for a new store, nobody knows better")
        self.assertEqual((line.partner_id.name, line.uom_id, line.product_qty), ("Nursery World", self.bag, 9))
        self.assertEqual(self.row(self.soil, store={"name": "nursery world"})["buy"]["store"], line.partner_id.id, "the next time it is known")

    def test_what_the_page_shows_is_ordered(self):
        """Somebody changed the price a minute ago. The page still shows the old one, and nobody typed it: then Dana looks again."""
        self.soil.seller_ids.price = 14
        with self.assertRaisesRegex(UserError, "just changed the price of “Potting soil”"):
            self.order(price=12.5, typed=False)
        self.assertEqual(self.order(price=12.5).order_line.price_unit, 12.5, "she typed it")
        self.assertEqual(self.soil.seller_ids.price, 12.5)
        self.assertEqual(self.order(price=0, known=self.soil.purchase_order_line_ids.ids).order_line.price_unit, 0, "she took the price away")
        self.assertEqual(self.soil.seller_ids.price, 12.5, "a price of 0 is never kept")

    def test_the_store_without_any_price(self):
        """Nobody wrote a price down, and still the page knows where it was bought."""
        order = self.order(self.gloves, 2, store=False, store_name="Corner Hardware")
        self.assertFalse(self.gloves.seller_ids)
        self.assertEqual((self.row(self.gloves)["buy"]["store"], self.row(self.gloves)["buy"]["price"]), (order.partner_id.id, 0))
        self.page.with_user(self.dana).supplies_rhythm(order.partner_id.id, every=7, lead=4)
        self.assertEqual((self.row(self.gloves)["buy"]["every"], self.row(self.gloves)["buy"]["lead"]), (7, 4))

    def test_somebody_at_a_store(self):
        """In the price list, the vendor can be a person who belongs to a company. The page shows that store, so it has to be possible to order there."""
        bob = self.env["res.partner"].create({"name": "Bob", "parent_id": self.store.id, "type": "contact"})
        self.gloves.seller_ids = [Command.create({"partner_id": bob.id, "price": 8})]
        self.assertEqual(self.row(self.gloves)["buy"]["store_name"], "Bob")
        self.assertEqual(self.order(self.gloves, 2, store=bob.id).partner_id, bob)

    def test_the_usual_store_stays(self):
        self.order(self.soil, 1, store=False, store_name="Market on Sunday", price=1)
        buy = self.row(self.soil)["buy"]
        self.assertEqual((buy["store"], buy["price"]), (self.store.id, 12.5), "bought once somewhere else, and cheaper")

    def test_prices_in_steps(self):
        self.count(self.soil, 2)
        before = self.row(self.soil)["buy"]
        self.soil.seller_ids.copy({"min_qty": 100, "price": 9})
        buy = self.row(self.soil)["buy"]
        self.assertEqual((buy["price"], buy["quantity"]), (12.5, before["quantity"]), "100 are cheaper, but nobody needs 100")

    def test_has_to_be_approved(self):
        """Above an amount, Odoo can ask a second person. That stays so."""
        self.env.company.write({"po_double_validation": "two_step", "po_double_validation_amount": 100})
        order = self.order(quantity=20)
        self.assertEqual(order.state, "to approve")
        self.assertTrue(self.row(self.soil)["coming"][0]["approval"])
        with self.assertRaises(UserError):
            self.here(order, 20)
        order.order_line = [Command.create({"product_id": self.supply("Rose", self.bag, None, is_supply=False).id, "product_qty": 200, "price_unit": 5})]
        self.page.with_user(self.dana).supplies_not_coming(order.id)
        self.assertEqual((order.state, order.order_line[1].product_qty, self.row(self.soil)["coming"]), ("to approve", 200, []), "the roses are still wanted")

    def test_nonsense(self):
        for quantity in (0, -3, "x"):
            with self.assertRaises(UserError):
                self.order(quantity=quantity)
        with self.assertRaises(UserError):
            self.page.with_user(self.dana).supplies_order(self.store.id, [])
        with self.assertRaises(UserError):
            self.page.with_user(self.dana).supplies_order(self.store.id, [{"supply": self.soil.id, "quantity": 1, "unit": self.box.id}])

    def test_another_day(self):
        order = self.order()
        day = fields.Date.today() + timedelta(days=9)
        self.page.with_user(self.dana).supplies_another_day(order.id, fields.Date.to_string(day))
        self.assertEqual(self.row(self.soil)["coming"][0]["day"], fields.Date.to_string(day))

    def test_late(self):
        order = self.order(day=fields.Date.to_string(fields.Date.today() - timedelta(days=3)))
        page = self.page.with_user(self.owen).supplies_page()
        self.assertEqual([one["late"] for one in page["orders"] if one["id"] == order.id], [True])
        self.assertTrue(self.row(self.soil)["coming"][0]["late"])
