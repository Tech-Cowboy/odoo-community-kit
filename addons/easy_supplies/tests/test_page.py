"""What the page shows, to whom, and in which words."""
from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from ..models.pace import Pace
from .common import Nursery


@tagged("post_install", "-at_install")
class TestPage(Nursery):
    def test_words(self):
        page = self.page
        self.assertEqual([page._amount(number, "Bag") for number in (0.5, 1, 1.5, 2, 12, 0)], ["½ bag", "1 bag", "1½ bags", "2 bags", "12 bags", "0 bags"])
        words = {"Box": "2 boxes", "Units": "2 units", "Boxes": "2 boxes", "kg": "2 kg", "Pack of 6": "2 Pack of 6", "fl oz (US)": "2 fl oz (US)"}
        self.assertEqual({name: page._amount(2, name) for name in words}, words)
        self.assertEqual([page._amount(1, name) for name in ("Units", "Boxes", "Piece")], ["1 unit", "1 box", "1 piece"])
        self.assertEqual([page._how_long(days) for days in (0.4, 1.9, 9.2, 20, 100, 500)],
                         ["not even a day", "about 1 day", "about 9 days", "about 3 weeks", "about 3 months", "more than a year"])

    def test_how_things_are(self):
        self.assertEqual((self.row(self.soil)["state"], self.row(self.soil)["amount"]), ("unknown", "not counted yet"))
        self.count(self.soil, 6.5, ago=20)
        self.count(self.soil, 2.25)
        row = self.row(self.soil)
        # one lasts 5 days; it takes 3 days to come, and a week to spare
        self.assertEqual((row["amount"], row["lasts"], row["state"]), ("2¼ bags", "about 10 days", "low"))
        self.count(self.soil, 0, who=self.theo)
        self.assertEqual((self.row(self.soil)["state"], self.row(self.soil)["amount"]), ("out", "none left"))

    def test_what_should_be_left(self):
        """Counted ten days ago, and people went on using it."""
        self.count(self.soil, 10, ago=30)
        self.count(self.soil, 6, ago=10)
        row = self.row(self.soil)
        self.assertEqual((row["amount"], row["lasts"]), ("about 4 bags", "about 3 weeks"))
        self.assertEqual(self.books(self.soil), 6, "Odoo's books only change when somebody counts")

    def test_only_a_name(self):
        """Somebody adds a supply in a hurry: no kind, no place, no store, no picture."""
        ties = self.env["product.template"].with_user(self.dana).create({
            "name": "Zip ties", "is_supply": True, "is_storable": True, "categ_id": False}).product_variant_id
        row = self.row(ties)
        self.assertEqual((row["kind"], row["places"], row["photo"], row["state"]), ("", [], False, "unknown"))
        self.assertEqual((row["buy"]["store"], row["buy"]["quantity"]), (False, 1))
        self.page.with_user(self.owen).supplies_report(ties.id, left=2)
        self.assertEqual((self.row(ties)["amount"], self.row(ties)["state"]), ("2 units", "low"))

    def test_what_happened(self):
        self.count(self.soil, 6, ago=20)
        self.count(self.soil, 2)
        self.here(self.order(quantity=3), 3, who=self.theo)
        happened = self.page.with_user(self.owen).supplies_details(self.soil.id)["happened"]
        self.assertEqual([(one["kind"], one["amount"], one["who"]) for one in happened],
                         [("came", "3 bags", "Theo Test"), ("count", "4 bags", "Owen Test"), ("start", "6 bags", "Owen Test")], "the newest first")

    def test_guess_until_somebody_counts(self):
        self.gloves.supply_days = 7.5
        self.count(self.gloves, 2)
        details = self.page.with_user(self.owen).supplies_details(self.gloves.id)
        self.assertEqual((self.row(self.gloves)["lasts"], details["pace"]["guess"]), ("about 2 weeks", True))
        self.count(self.soil, 6, ago=21)
        self.count(self.soil, 3)
        pace = self.page.with_user(self.owen).supplies_details(self.soil.id)["pace"]
        self.assertEqual(pace["text"], "One bag lasts about 7 days.")
        half = self.page._pace_in_words(self.soil, Pace(0.4, "guess", 0, None))
        self.assertEqual(half["text"], "One bag lasts about 2½ days.")
        self.assertIn("Learned from 2 counts since", pace["how"])

    def test_low_at(self):
        self.soil.supply_low_at = 5
        self.count(self.soil, 6)
        self.assertEqual(self.row(self.soil)["state"], "enough")
        self.count(self.soil, 5, who=self.theo)
        self.assertEqual(self.row(self.soil)["state"], "low")

    def test_places_have_short_names(self):
        shelf = self.env["stock.location"].create({"name": "Shelf 2", "location_id": self.shed.id})
        self.gloves.supply_place_id = shelf
        self.count(self.soil, 2)
        self.count(self.soil, 1, place=self.office)
        self.assertEqual([place["name"] for place in self.row(self.soil)["places"]], ["Potting shed", "Office"])
        self.assertEqual(self.row(self.gloves)["places"][0]["name"], "Potting shed, Shelf 2")
        self.assertEqual(self.shed.display_name, f"{self.main.display_name}/Potting shed", "Odoo's own name stays as it is")

    def test_nothing_that_is_sold(self):
        rose = self.supply("Rose", self.bag, self.shed, is_supply=False)
        self.assertNotIn(rose.id, [row["id"] for row in self.page.with_user(self.dana).supplies_page()["supplies"]])
        self.assertNotIn("Rose", str(self.page.with_user(self.dana).supplies_page()))

    def test_prices_only_for_whoever_orders(self):
        self.count(self.soil, 0)
        self.order()
        page = self.page.with_user(self.owen).supplies_page()
        self.assertNotIn("buy", page["supplies"][0])
        self.assertNotIn("total", page["orders"][0])
        self.assertFalse(page["buyer"])
        self.assertEqual(self.page.with_user(self.dana).supplies_page()["orders"][0]["total"], 50)
        prices = self.env["product.supplierinfo"].with_user(self.owen).search([("product_tmpl_id", "=", self.soil.product_tmpl_id.id)])
        self.assertFalse(prices, "not over the API either")
        self.assertEqual(self.env["product.supplierinfo"].with_user(self.dana).search([("product_tmpl_id", "=", self.soil.product_tmpl_id.id)]).price, 12.5)

    def test_customers_see_nothing(self):
        visitor = new_test_user(self.env, "visitor@example.com", "base.group_portal", email="visitor@example.com")
        page = self.page.with_user(visitor)
        for call in (
            page.supplies_page, page.supplies_stores, lambda: page.supplies_details(self.soil.id), lambda: page.supplies_report(self.soil.id),
            lambda: page.supplies_count([]), lambda: page.supplies_here(1, []), lambda: page.supplies_order(1, []), lambda: page.supplies_rhythm(1, 7),
            lambda: page.supplies_another_day(1, "2030-01-01"), lambda: page.supplies_not_coming(1), lambda: page.supplies_answer(1),
        ):
            with self.assertRaises(AccessError):
                call()

    def test_only_with_the_tick(self):
        """Everything that is for whoever orders, called by somebody else, as a browser can do it."""
        order = self.order()
        page = self.page.with_user(self.owen)
        for call in (
            lambda: page.supplies_order(self.store.id, [{"supply": self.soil.id, "quantity": 1}]), lambda: page.supplies_stores("a"),
            lambda: page.supplies_rhythm(self.store.id, 3), lambda: page.supplies_another_day(order.id, "2030-01-01"),
            lambda: page.supplies_not_coming(order.id), lambda: page.supplies_answer(1, "No"),
            lambda: self.soil.with_user(self.owen).write({"supply_low_at": 2}),
            lambda: self.env["easy.supply.report"].with_user(self.owen).create({"name": "x"}),
        ):
            with self.assertRaises(AccessError):
                call()

    def test_buyer_only_changes_supplies(self):
        """Dana has no rights in Inventory. She keeps the list of supplies, and nothing else."""
        rose = self.supply("Rose", self.bag, self.shed, is_supply=False)
        self.soil.with_user(self.dana).write({"supply_low_at": 2, "name": "Potting soil, peat-free"})
        with self.assertRaises(AccessError):
            rose.with_user(self.dana).is_supply = True
        with self.assertRaises(AccessError):
            self.env["product.template"].with_user(self.dana).create({"name": "Rose bush"})
        with self.assertRaises(AccessError):
            self.main.with_user(self.dana).name = "Mine"
        new = self.env["product.template"].with_user(self.dana).create({"name": "Twine", "is_supply": True, "is_storable": True, "uom_id": self.box.id})
        self.assertEqual(self.row(new.product_variant_id)["amount"], "not counted yet")
        place = self.env["stock.location"].with_user(self.dana).with_context(default_is_supply_place=True, default_usage="internal").create({"name": "Cooler"})
        self.assertEqual(place.location_id, self.main)
