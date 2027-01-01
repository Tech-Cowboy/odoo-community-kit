"""Two companies in one Odoo: each has its own shelves, its own orders and its own people who order."""
from unittest.mock import patch

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import new_test_user, tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestCompanies(Nursery):
    def test_each_for_itself(self):
        """The same soil is used in both. Low in one says nothing about the other."""
        other = self.env["res.company"].create({"name": "Juniper Lane North"})
        both = new_test_user(
            self.env, "both@juniperlane.example", "base.group_user,easy_supplies.group_buyer", name="Both", tz="America/Chicago", notification_type="inbox",
            company_id=other.id, company_ids=[Command.set((other | self.env.company).ids)])
        north = self.page.with_user(both).with_company(other)

        def in_the_north():
            return next(row for row in north.supplies_page()["supplies"] if row["id"] == self.soil.id)

        self.count(self.soil, 2)
        row = in_the_north()
        self.assertEqual((row["amount"], row["places"]), ("not counted yet", []))
        north.supplies_count([{"supply": self.soil.id, "count": 40}])
        self.assertEqual((self.row(self.soil)["amount"], in_the_north()["amount"]), ("2 bags", "40 bags"))

        self.page.with_user(self.owen).supplies_report(self.soil.id)
        self.assertFalse(in_the_north()["report"])
        self.assertEqual(self.heard(both), ["Runs low: Potting soil"], "works in both")
        order = self.order()
        self.assertFalse(in_the_north()["coming"])
        with self.assertRaises(UserError):
            north.supplies_here(order.id, [])
        with self.assertRaises(UserError):  # a shelf of the first company
            north.supplies_count([{"supply": self.soil.id, "place": self.shed.id, "count": 1}])

    def test_a_branch(self):
        """What belongs to the company is on the page of its branch as well. Not the other way around."""
        branch = self.env["res.company"].create({"name": "Juniper Lane Kiosk", "parent_id": self.env.company.id})
        self.soil.company_id = self.env.company
        self.gloves.write({"supply_place_id": False, "company_id": branch.id})
        self.dana.company_ids |= branch
        page = self.page.with_user(self.dana)
        there, here = ([row["name"] for row in one.supplies_page()["supplies"]] for one in (page.with_company(branch), page))
        self.assertEqual([[name in names for name in ("Potting soil", "Gloves")] for names in (there, here)], [[True, True], [True, False]])
        page.with_company(branch).supplies_count([{"supply": self.soil.id, "count": 3}])
        self.assertEqual(self.books(self.soil), 0, "each has its own shelves")

    def test_only_for_the_other_company(self):
        other = self.env["res.company"].create({"name": "Juniper Lane North"})
        self.gloves.write({"supply_place_id": False, "company_id": other.id})
        self.assertNotIn("Gloves", [row["name"] for row in self.page.with_user(self.dana).supplies_page()["supplies"]])
        with self.assertRaises(UserError):
            self.page.with_user(self.dana).supplies_details(self.gloves.id)

    def test_without_a_warehouse(self):
        """Odoo makes a warehouse for the first company only, and for every other one inside automatic tests. So here the test is hidden from it."""
        with patch("odoo.modules.module.current_test", False):
            other = self.env["res.company"].create({"name": "Juniper Lane North"})
        warehouses = self.env["stock.warehouse"].with_company(other)
        self.assertFalse(warehouses.search([("company_id", "=", other.id)]), "as on a real server")
        buyer, nora = (
            new_test_user(self.env, f"{name}@juniperlane.example", groups, name=name.title(), notification_type="inbox",
                          company_id=other.id, company_ids=[Command.set(other.ids)], tz="America/Chicago")
            for name, groups in (("buyer", "base.group_user,easy_supplies.group_buyer"), ("nora", "base.group_user")))
        page, hers = self.page.with_user(nora).with_company(other), self.page.with_user(buyer).with_company(other)
        self.assertFalse(page.supplies_page()["warehouse"], "the page says so before anybody has counted a whole shelf")
        for call in (
            lambda: page.supplies_count([{"supply": self.gloves.id, "count": 3}]),
            lambda: hers.supplies_order(self.store.id, [{"supply": self.gloves.id, "quantity": 1, "unit": self.box.id}]),
            lambda: self.env["stock.location"].with_user(buyer).with_context(default_is_supply_place=True, default_usage="internal").name_create("Cooler"),
        ):
            with self.assertRaisesRegex(UserError, "Juniper Lane North has no warehouse yet"), self.cr.savepoint():
                call()
        page.supplies_report(self.gloves.id, left=2)
        self.assertEqual(self.heard(buyer), ["Runs low: Gloves"], "saying that something runs low needs no warehouse")

        warehouses.create({"name": "North", "code": "NORTH", "company_id": other.id})
        self.assertTrue(page.supplies_page()["warehouse"])
        page.supplies_count([{"supply": self.gloves.id, "count": 3}])
        order = hers.supplies_order(self.store.id, [{"supply": self.gloves.id, "quantity": 2, "unit": self.box.id}])
        line = page.supplies_page()["orders"][0]["lines"][0]
        page.supplies_here(order["id"], [{"line": line["id"], "came": 2, "expected": 2}])
        self.assertEqual(next(row for row in page.supplies_page()["supplies"] if row["id"] == self.gloves.id)["amount"], "5 boxes")
