from datetime import datetime, timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import PAGE, ManagerCase

NOW = "2026-06-10 15:00:00"


@tagged("post_install", "-at_install")
class TestOrders(ManagerCase):
    def setUp(self):
        super().setUp()
        self.needs("purchase.order")
        self.startClassPatcher(freeze_time(NOW))
        self.shop = self.env["res.partner"].create({"name": "Maple Street Pottery"})
        self.pots = self.env["product.product"].create({"name": "Clay pots", "type": "consu", "supplier_taxes_id": False})

    def order(self, amount=40, price=9.5, due=datetime(2026, 6, 14, 16), confirm=False):
        order = self.env["purchase.order"].create({"partner_id": self.shop.id, "user_id": self.users["dana"].id, "order_line": [
            (0, 0, {"product_id": self.pots.id, "product_qty": amount, "price_unit": price, "date_planned": due}),
            (0, 0, {"product_id": self.pots.id, "product_qty": 2, "price_unit": 1, "date_planned": due + timedelta(hours=1)})]})
        if confirm:
            order.button_confirm()
        return order

    def test_confirm(self):
        order = self.order()
        row = self.row("dana", "orders", order)
        self.assertEqual((row["title"], row["text"]), ("Maple Street Pottery", "40 Clay pots, 2 Clay pots"))
        self.assertIn("382.00", row["side"])
        self.assertEqual(row["buttons"][0]["ask"], "sure")
        answer = self.press("dana", "orders", order, "confirm")
        self.assertEqual((order.state, answer["gone"]), ("purchase", True))
        self.assertNotIn("undo", answer)
        self.assertIn("answered already", self.press("dana", "orders", order, "confirm")["say"])

    def test_a_question_from_odoo_is_not_a_yes(self):
        """With Purchase Alternative installed, button_confirm opens a window and leaves the order in draft. The page must not claim it was
        ordered; it says to open it in Odoo."""
        order = self.order()
        with patch.object(type(order), "button_confirm", lambda self: {"type": "ir.actions.act_window"}):
            with self.assertRaisesRegex(UserError, "open it in Odoo"):
                self.press("dana", "orders", order, "confirm")
        self.assertEqual(order.state, "draft")

    def test_an_order_with_an_alternative(self):
        """The same with the real app: another shop was asked for a price too, and Odoo wants to know what becomes of that one."""
        if "alternative_po_ids" not in self.env["purchase.order"]._fields:
            self.skipTest("Not installed here: Purchase Alternative")
        order, other = self.order(), self.order(price=8)
        order.alternative_po_ids = [(4, other.id)]
        with self.assertRaisesRegex(UserError, "open it in Odoo"):
            self.press("dana", "orders", order, "confirm")
        self.assertEqual((order.state, other.state), ("draft", "draft"))

    def test_the_same_rules_as_odoos_own_button(self):
        """This company wants a cost center on every order. Without one, the order can't be confirmed here either."""
        centers = self.env.ref("analytic.analytic_plan_projects")
        centers.default_applicability = "mandatory"
        greenhouse = self.env["account.analytic.account"].create({"name": "Greenhouse", "plan_id": centers.id})
        order = self.order()
        with self.assertRaisesRegex(ValidationError, "analytic"):
            self.press("dana", "orders", order, "confirm")
        self.assertEqual(order.state, "draft")
        order.order_line.analytic_distribution = {str(greenhouse.id): 100}
        self.press("dana", "orders", order, "confirm")
        self.assertEqual(order.state, "purchase")

    def test_not_needed_and_undo(self):
        order = self.order()
        answer = self.press("dana", "orders", order, "drop")
        self.assertEqual(order.state, "cancel")
        self.undo("dana", "orders", order, "drop", answer)
        self.assertEqual((order.state, self.part("dana", "orders")["count"]), ("draft", 1))

    def test_written_for_a_customer(self):
        """With Inventory and a product that is bought when it's sold, Odoo also cancels what goes out to the customer. Undo can't bring that
        back, so it asks before, and there is no Undo."""
        if "move_dest_ids" not in self.env["purchase.order.line"]._fields:
            self.skipTest("Not installed here: Inventory for Purchase")
        out = self.env.ref("stock.stock_location_stock"), self.env.ref("stock.stock_location_customers")
        move = self.env["stock.move"].create({
            "product_id": self.pots.id, "product_uom_qty": 40, "location_id": out[0].id, "location_dest_id": out[1].id, "procure_method": "make_to_order"})
        alone, order = self.order(), self.order()
        order.order_line[0].move_dest_ids = move
        self.join("kim", PAGE, "purchase.group_purchase_user")
        self.assertEqual([self.row("kim", "orders", one)["buttons"][1].get("ask") for one in (alone, order)], [None, "sure"])
        answer = self.press("kim", "orders", order, "drop")
        self.assertEqual((order.state, move.procure_method), ("cancel", "make_to_stock"), "So it isn't only the order that changed")
        self.assertNotIn("undo", answer)

    def test_large_amounts_need_the_right_person(self):
        """Odoo's own limit. A buyer says yes, then it waits for a purchase manager, and is gone from the page of the buyer."""
        self.env.company.write({"po_double_validation": "two_step", "po_double_validation_amount": 100})
        self.join("kim", PAGE, "purchase.group_purchase_user")
        order = self.order()
        self.assertIn("has to approve it as well", self.press("kim", "orders", order, "confirm")["say"])
        self.assertEqual((order.state, self.part("kim", "orders")["count"], self.part("dana", "orders")["count"]), ("to approve", 0, 1))
        self.press("dana", "orders", order, "confirm")
        self.assertEqual(order.state, "purchase")

    def test_a_late_delivery_came(self):
        order = self.order(due=datetime(2026, 6, 8, 16), confirm=True)
        self.assertEqual(self.row("dana", "deliveries", order)["late"], "2 days late")
        if not order.show_receive_button:
            buttons = [button["name"] for button in self.row("dana", "deliveries", order)["buttons"]]
            self.assertEqual(buttons, ["tomorrow"], "With Inventory, what came is counted there")
            return
        order.order_line[1].qty_received = 1
        answer = self.press("dana", "deliveries", order, "came")
        self.assertEqual(order.order_line.mapped("qty_received"), [40, 2])
        self.undo("dana", "deliveries", order, "came", answer)
        self.assertEqual(order.order_line.mapped("qty_received"), [0, 1])
        self.assertEqual(self.part("dana", "deliveries")["count"], 1)

    def counted(self, *received):
        """A late order where somebody writes down by hand what came, and how much of each line is here."""
        order = self.order(due=datetime(2026, 6, 8, 16), confirm=True)
        if not order.show_receive_button:
            self.skipTest("With Inventory, what came is counted there")
        for line, number in zip(order.order_line, received):
            line.qty_received = number
        self.join("kim", PAGE, "purchase.group_purchase_user")
        return order

    def test_somebody_corrects_what_came(self):
        """Only the line changes then, and not the order. Undo may not write over it."""
        order = self.counted(15, 2)
        answer = self.press("dana", "deliveries", order, "came")
        self.as_a_colleague("kim", order.order_line[0], {"qty_received": 30})
        with self.assertRaisesRegex(UserError, "Kim Test has changed it since"):
            self.undo("dana", "deliveries", order, "came", answer)
        self.assertEqual(order.order_line.mapped("qty_received"), [30, 2])

    def test_somebody_counted_before_the_answer(self):
        """The row said that 25 are missing. By now it is known that 35 are."""
        order = self.counted(15, 2)
        seen = self.row("dana", "deliveries", order)["seen"]
        self.as_a_colleague("kim", order.order_line[0], {"qty_received": 5})
        self.assertIn("changed since", self.press("dana", "deliveries", order, "came", seen=seen)["say"])
        self.assertEqual(order.order_line.mapped("qty_received"), [5, 2])
        self.as_a_colleague("kim", order.order_line[0], {"qty_received": 40})
        self.assertEqual(self.press("dana", "deliveries", order, "came", seen=seen)["say"], "Kim Test was faster: It's here.")

    def test_more_came_than_was_ordered(self):
        """Odoo's own button makes the ordered number of every line, also where more is here."""
        order = self.counted(15, 3)
        answer = self.press("dana", "deliveries", order, "came")
        self.assertEqual((order.order_line.mapped("qty_received"), answer["say"]), ([40, 3], f"Good. All of {order.name} is here."))
        self.undo("dana", "deliveries", order, "came", answer)
        self.assertEqual(order.order_line.mapped("qty_received"), [15, 3])

    def test_another_line_than_they_have_read(self):
        """The same amount, but something else is ordered. Only the line says so."""
        order, trays = self.order(), self.env["product.product"].create({"name": "Seed trays", "type": "consu"})
        seen = self.row("dana", "orders", order)["seen"]
        self.join("kim", PAGE, "purchase.group_purchase_user")
        self.as_a_colleague("kim", order.order_line[0], {"product_id": trays.id, "price_unit": 9.5, "product_qty": 40})
        self.assertIn("changed since", self.press("dana", "orders", order, "confirm", seen=seen)["say"])
        self.assertEqual(order.state, "draft")

    def test_expected_tomorrow(self):
        order = self.order(due=datetime(2026, 6, 8, 16), confirm=True)
        answer = self.press("dana", "deliveries", order, "tomorrow")
        self.assertEqual((order.date_planned, answer["gone"]), (datetime(2026, 6, 11, 16), True))
        self.undo("dana", "deliveries", order, "tomorrow", answer)
        self.assertEqual(order.order_line.mapped("date_planned"), [datetime(2026, 6, 8, 16), datetime(2026, 6, 8, 17)])

    def in_two_parts(self, first, second):
        """One order, and its two lines come on different days."""
        order = self.order(due=first, confirm=True)
        order.order_line[1].date_planned = second
        return order

    def test_a_part_that_is_here_isnt_late(self):
        """The day of an order is the first one of its lines. When that part has come, nothing is late until the other day is over."""
        order = self.in_two_parts(datetime(2026, 1, 8, 16), datetime(2026, 6, 20, 16))
        self.assertEqual(self.part("dana", "deliveries")["count"], 1)
        order.order_line[0].qty_received = 40
        self.assertEqual(self.part("dana", "deliveries")["count"], 0)
        self.assertIn("Expected Sat", self.press("dana", "deliveries", order, "tomorrow")["say"], "And a page that is older says when the rest comes")
        order.order_line[1].date_planned = datetime(2026, 6, 9, 16)
        row = self.row("dana", "deliveries", order)
        self.assertEqual((row["text"], row["late"], row["day"]), ("2 Clay pots", "1 day late", "2026-06-09"))
        self.assertEqual(self.env["purchase.order"].search(self.part("dana", "deliveries")["all"]["domain"]), order, "See all opens the same ones")

    def test_only_the_late_part_moves(self):
        first, second = datetime(2026, 6, 8, 16), datetime(2026, 6, 13, 16)
        order = self.in_two_parts(first, second)
        self.assertEqual(self.row("dana", "deliveries", order)["text"], "40 Clay pots")
        answer = self.press("dana", "deliveries", order, "tomorrow")
        self.assertEqual((order.order_line.mapped("date_planned"), answer["gone"]), ([datetime(2026, 6, 11, 16), second], True))
        week = [[thing["text"] for thing in day["things"]] for day in self.by("dana").show()["week"]]
        self.assertEqual(week, [[], ["Maple Street Pottery"], [], ["Maple Street Pottery"], [], [], []], "Each part on its own day")
        self.undo("dana", "deliveries", order, "tomorrow", answer)
        self.assertEqual(order.order_line.mapped("date_planned"), [first, second])

    def test_only_the_late_part_came(self):
        order = self.in_two_parts(datetime(2026, 6, 8, 16), datetime(2026, 6, 20, 16))
        order.order_line[0].qty_received = 15
        self.assertEqual(self.row("dana", "deliveries", order)["text"], "25 Clay pots", "What is still missing")
        self.later(order, seconds=-1)
        if not order.show_receive_button:
            return  # with Inventory, what came is counted there
        answer = self.press("dana", "deliveries", order, "came")
        self.assertEqual((order.order_line.mapped("qty_received"), answer["gone"]), ([40, 0], True))
        self.undo("dana", "deliveries", order, "came", answer)
        self.assertEqual(order.order_line.mapped("qty_received"), [15, 0])

    def test_not_for_whoever_keeps_the_books(self):
        """In Odoo they may change orders, because of the bills. But it isn't up to them what is bought."""
        self.join("pat", PAGE, "account.group_account_invoice")
        order, late = self.order(), self.order(due=datetime(2026, 6, 8, 16), confirm=True)
        self.assertTrue(order.with_user(self.users["pat"]).has_access("write"))
        for part, one, button in (("orders", order, "confirm"), ("deliveries", late, "tomorrow")):
            self.assertEqual(self.part("pat", part)["count"], 0)
            with self.assertRaisesRegex(UserError, "isn't on your page"):
                self.press("pat", part, one, button)

    def test_not_without_the_right(self):
        order = self.order()
        self.assertEqual(self.part("owen", "orders")["count"], 0)
        with self.assertRaises(UserError):
            self.press("owen", "orders", order, "confirm")
        self.assertEqual(order.state, "draft")
