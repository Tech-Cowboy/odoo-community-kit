"""The value of the stock, and people who use Inventory for what they sell."""
from odoo import Command
from odoo.tests import tagged

from odoo.addons.easy_supplies import uninstall_hook

from .common import Nursery


@tagged("post_install", "-at_install")
class TestBooks(Nursery):
    def entries(self):
        return self.env["account.move"].search_count([])

    def test_no_entries_by_themselves(self):
        """As Odoo comes, neither a count nor a delivery writes anything into the accounts."""
        before = self.entries()
        self.count(self.soil, 6, ago=9)
        self.count(self.soil, 2)
        self.here(self.order(quantity=4), 4)
        self.assertEqual(self.entries(), before)
        self.assertEqual(self.soil.standard_price, 0, "the cost of the product is not touched")

    def test_same_as_odoos_own_count(self):
        """With a value for each movement, a count on our page books exactly what a count in Inventory books."""
        accounts = self.env["account.account"].create([
            {"name": name, "code": code, "account_type": kind}
            for name, code, kind in (("Stock of supplies", "199801", "asset_current"), ("Used up", "699801", "expense"))])
        kind = self.env["product.category"].create({
            "name": "Valued", "property_valuation": "real_time", "property_cost_method": "standard",
            "property_stock_valuation_account_id": accounts[0].id})
        loss = self.env["product.template"]._fields["property_stock_inventory"].get_company_dependent_fallback(self.soil.product_tmpl_id)
        loss.valuation_account_id = accounts[1]
        ours, theirs = (self.supply(name, self.bag, self.shed, categ_id=kind.id, standard_price=10) for name in ("Ours", "Theirs"))

        def booked(product):
            lines = self.env["account.move.line"].search([("product_id", "=", product.id)])
            return sorted(lines.mapped(lambda line: (line.account_id.code, line.balance)))

        for number in (6, 2):
            self.count(ours, number)
            self.env["stock.quant"].with_context(inventory_mode=True).create({
                "product_id": theirs.id, "location_id": self.shed.id, "inventory_quantity": number}).action_apply_inventory()
        self.assertEqual(booked(ours), booked(theirs))
        balance = sum(self.env["account.move.line"].search([("product_id", "=", ours.id), ("account_id", "=", accounts[0].id)]).mapped("balance"))
        self.assertEqual(balance, 20 if booked(theirs) else 0)

    def test_other_products_are_left_alone(self):
        """A product that is sold keeps going where Odoo puts it, even if somebody once gave it a place for supplies."""
        rose = self.supply("Rose", self.bag, self.shed, is_supply=False)
        order = self.env["purchase.order"].create({"partner_id": self.store.id, "order_line": [Command.create({"product_id": rose.id, "product_qty": 3})]})
        order.button_confirm()
        order.picking_ids.button_validate()
        self.assertEqual((self.books(rose, self.shed), self.books(rose)), (0, 3))

    def test_a_rule_made_in_inventory_comes_first(self):
        self.env["stock.putaway.rule"].create({"product_id": self.soil.id, "location_in_id": self.main.id, "location_out_id": self.office.id})
        order = self.order(quantity=3)
        order.picking_ids.button_validate()
        self.assertEqual(self.books(self.soil, self.office), 3)

    def test_what_can_be_a_supply(self):
        with self.assertRaisesRegex(Exception, "can't be a supply"):
            self.env["product.template"].create({"name": "Cleaning", "type": "service", "is_supply": True})
        with self.assertRaisesRegex(Exception, "can't be a supply"):
            self.env["product.template"].create({"name": "Batch", "is_storable": True, "tracking": "lot", "is_supply": True})

    def test_taken_off_again(self):
        """Photos and settings are not Odoo's to clean up."""
        parameters = self.env["ir.config_parameter"]
        self.env["res.config.settings"].create({"supplies_everybody": True, "supplies_morning": False, "supplies_soon": 5}).execute()
        self.page.with_user(self.owen).supplies_report(self.soil.id, photo=self.photo())
        photos = [("res_model", "=", "easy.supply.photo")]
        self.assertTrue(parameters.search([("key", "=like", "easy_supplies.%")]) and self.env["ir.attachment"].search([*photos, ("res_field", "!=", False)]))
        uninstall_hook(self.env)
        self.assertFalse(parameters.search([("key", "=like", "easy_supplies.%")]))
        self.assertFalse(self.env["ir.attachment"].search([*photos, ("res_field", "!=", False)]))

    def test_tick_at_a_person(self):
        self.owen.orders_supplies = True
        self.assertTrue(self.owen.has_group("easy_supplies.group_buyer"))
        self.owen.orders_supplies = False
        self.assertFalse(self.owen.has_group("easy_supplies.group_buyer"))
        self.assertTrue(self.owen.has_group("base.group_user"))
