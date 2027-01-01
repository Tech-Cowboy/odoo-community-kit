"""Somebody says that something runs low: who hears it, how often, and what becomes of it."""
import base64

from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestReport(Nursery):
    def say(self, who=None, product=None, **values):
        return self.page.with_user(who or self.owen).supplies_report((product or self.soil).id, **values)

    def last(self):
        return self.env["easy.supply.report"].search([], limit=1)

    def test_told_once(self):
        answer = self.say(left=0.5, note="The bag is open")
        self.assertEqual(answer["told"], ["Dana Test"])
        self.assertEqual(self.heard(self.dana), ["Runs low: Potting soil"])
        self.assertEqual(self.books(self.soil), 0.5, "how many are left is a count as well")
        self.assertEqual((self.last().left, self.row(self.soil)["report"]["note"]), ("½ bag", "The bag is open"))
        self.say(self.theo, left=0, note="We need the coarse one")
        self.say(self.owen, left=0, note="The bag is open")
        self.assertEqual(self.heard(self.dana), ["Runs low: Potting soil"], "she knows")
        self.assertEqual(self.last().note, "The bag is open · We need the coarse one", "nothing that somebody wrote gets lost")
        self.assertEqual((self.last().user_ids, self.last().left), (self.owen | self.theo, "none"))

    def test_somebody_counted_in_the_meantime(self):
        """Owen's page showed 6. Theo has counted 5 since then, and Owen says 2. Dana hears it, but nothing is written over without asking."""
        self.count(self.soil, 6, ago=9)
        self.count(self.soil, 5, who=self.theo)
        clash = self.say(left=2, was=6)["clash"]
        self.assertEqual((clash["who"], clash["amount"], clash["count"], self.books(self.soil)), ("Theo Test", "5 bags", 2, 5))
        self.assertEqual((self.heard(self.dana), self.last().left), (["Runs low: Potting soil"], "2 bags"))
        self.page.with_user(self.owen).supplies_count([{"supply": self.soil.id, "place": clash["place"], "count": 2, "was": clash["now"]}])
        self.assertEqual(self.books(self.soil), 2, "he looked again")
        self.assertFalse(self.say(self.theo, left=1, was=2)["clash"], "nobody was there in between")
        self.assertEqual(self.books(self.soil), 1)

    def test_a_cancelled_order_runs_low_again(self):
        """Owen says it runs low, Dana orders, then the order is cancelled in Purchase. It is back on the list, and Owen hears."""
        self.say(self.owen)
        order = self.order(quantity=6)
        self.assertEqual(self.last().state, "ordered")
        order.button_cancel()
        self.assertEqual(self.last().state, "open", "it is on the list to be ordered again")
        self.assertEqual(self.heard(self.owen), ["Ordered: Potting soil", "Not coming after all: Potting soil"])

    def test_a_cancelled_receipt_runs_low_again(self):
        """The receipt itself is called off on Odoo's own pages: the same thing."""
        self.say(self.owen)
        order = self.order(quantity=6)
        order.picking_ids.action_cancel()
        self.assertEqual(self.last().state, "open")

    def test_reporting_again_after_the_order_fell_through(self):
        """The order is gone and nothing is on its way; someone says it runs low again. It is reopened and whoever orders hears it, once more."""
        self.say(self.owen)
        order = self.order(quantity=6)
        order.picking_ids.move_ids.sudo()._action_cancel()
        self.last().sudo().state = "ordered"  # as if the cancel had left it stuck
        self.assertEqual(self.say(self.theo, left=0)["told"], ["Dana Test"], "Dana is asked to order it again")
        self.assertEqual(self.last().state, "open")

    def test_what_became_of_it(self):
        """Both of them hear when it is ordered and when it is here. Dana did it, so she hears nothing."""
        self.say(self.owen)
        self.say(self.theo)
        order = self.order(quantity=6, day="2030-01-15")
        self.assertEqual(self.last().state, "ordered")
        self.assertIn("6 bags, should be here on Tuesday, January 15.", self.last().outcome)
        self.here(order, 6, who=self.theo)
        self.assertEqual(self.heard(self.owen), ["Ordered: Potting soil", "It's here: Potting soil"])
        self.assertEqual(self.heard(self.theo), ["Ordered: Potting soil"], "he put it on the shelf himself")
        self.assertEqual(self.heard(self.dana), ["Runs low: Potting soil"])
        self.assertIn("6 bags came: Potting shed.", self.last().outcome)
        self.say(self.owen)
        self.assertEqual(len(self.heard(self.dana)), 2, "the next time is a new one")

    def test_on_its_way_already(self):
        """Nobody has to be told. But whoever asked hears when it comes."""
        order = self.order()
        answer = self.say(left=0)
        self.assertEqual(answer["coming"][0]["name"], order.name)
        self.assertFalse(self.heard(self.dana))
        self.here(order, 4, who=self.theo)
        self.assertEqual(self.heard(self.owen), ["It's here: Potting soil"])

    def test_not_coming(self):
        self.say()
        order = self.order()
        self.page.with_user(self.dana).supplies_not_coming(order.id)
        self.assertEqual((order.state, self.last().state, self.row(self.soil)["state"]), ("cancel", "open", "low"))
        self.assertEqual(self.heard(self.owen), ["Ordered: Potting soil", "Not coming after all: Potting soil"])

    def test_answer(self):
        self.say()
        self.page.with_user(self.dana).supplies_answer(self.last().id, "Two more are in the back.")
        self.assertEqual((self.heard(self.owen), self.last().outcome), (["Answer: Potting soil"], "Answer: Two more are in the back."))
        self.assertFalse(self.row(self.soil)["report"])

    def test_not_on_the_list(self):
        page = self.page.with_user(self.owen)
        page.supplies_report(what="Hose clamps", note="Two inches")
        page.supplies_report(what="hose clamps")
        self.assertEqual(self.heard(self.dana), ["Please get: Hose clamps"])
        self.assertEqual([len(self.page.with_user(who).supplies_page()["asked"]) for who in (self.dana, self.owen, self.theo)], [1, 1, 0])
        with self.assertRaises(UserError):
            page.supplies_report(what="  ")
        with self.assertRaises(UserError):
            page.supplies_report(self.supply("Rose", self.bag, self.shed, is_supply=False).id)

    def test_asked_for_and_put_on_the_list(self):
        """Lena asked for hose clamps. Dana puts them on the list, and from then on it is a supply that runs low."""
        self.page.with_user(self.owen).supplies_report(what="hose clamps", note="For the hose behind the shop")
        asked, values = self.last(), {"name": "Hose clamps", "is_supply": True, "is_storable": True, "categ_id": False}
        clamps = self.env["product.template"].with_user(self.dana).with_context(supply_asked_for=asked.id).create(values).product_variant_id
        self.assertEqual((asked.product_id, asked.name, asked.state), (clamps, "Hose clamps", "open"))
        row = self.row(clamps)
        self.assertEqual((row["state"], row["report"]["note"]), ("low", "For the hose behind the shop"))
        self.assertFalse(self.page.with_user(self.dana).supplies_page()["asked"])
        self.order(clamps, 1)
        self.assertEqual(self.heard(self.owen), ["Ordered: Hose clamps"])
        # Only for whoever orders, only once, and only for what was not on the list
        self.page.with_user(self.owen).supplies_report(what="Buckets")
        second = self.last()
        self.env["product.template"].with_context(supply_asked_for=second.id).with_user(self.theo).sudo().create({**values, "name": "Sneaky"})
        self.env["product.template"].with_user(self.dana).with_context(supply_asked_for=asked.id).create({**values, "name": "More clamps"})
        self.assertEqual((second.product_id.id, asked.product_id), (False, clamps))

    def test_photo(self):
        self.say(photo=self.photo())
        self.assertEqual(len(self.last().photo_ids), 1)
        drawing = base64.b64encode(b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>").decode()
        self.assertTrue(self.say(product=self.gloves, photo=drawing)["photo_lost"])
        self.assertFalse(self.last().photo_ids)
        self.assertEqual(self.env["easy.supply.report"].with_user(self.theo).search_count([]), 0, "others don't see it, over the API either")

    def test_photos_of_two_people(self):
        """Both say the same about the soil. The second photo doesn't push out the first, and nobody but Dana sees what somebody else took."""
        self.say(photo=self.photo())
        self.say(self.theo, photo=self.photo("PNG"))
        photos = self.last().photo_ids
        self.assertEqual(photos.user_id, self.owen | self.theo)
        for who, sees in ((self.owen, 1), (self.theo, 1), (self.dana, 2), (new_test_user(self.env, "lena@juniperlane.example"), 0)):
            self.assertEqual(len(self.row(self.soil, who)["report"]["photos"]), sees)
            self.assertEqual(self.env["easy.supply.photo"].with_user(who).search_count([]), sees)
        with self.assertRaises(AccessError):
            photos.filtered(lambda photo: photo.user_id == self.theo).with_user(self.owen).read(["photo"])
        self.env.invalidate_all()
        self.assertEqual(self.last().with_user(self.owen).photo_ids.user_id, self.owen)
        with self.assertRaises(AccessError):
            photos.with_user(self.dana).write({"user_id": self.dana.id})

    def test_everybody_counts_is_off(self):
        self.env["ir.config_parameter"].set_bool("easy_supplies.everybody", False)
        self.say(left=2)
        self.assertEqual((self.last().left, self.books(self.soil)), ("2 bags", 0), "it is only what somebody says")

    def test_nobody_has_the_tick(self):
        self.dana.group_ids -= self.env.ref("easy_supplies.group_buyer")
        self.say()
        self.assertEqual(self.heard(self.env.ref("base.user_admin")), ["Runs low: Potting soil"])
