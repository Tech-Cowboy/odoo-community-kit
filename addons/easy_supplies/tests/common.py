"""A small nursery: Dana orders, everybody else has no rights in Inventory or Purchase at all."""
import base64
import io
from datetime import timedelta

from freezegun import freeze_time
from PIL import Image

from odoo import Command, fields
from odoo.tests import TransactionCase, new_test_user


class Nursery(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.tz = "America/Chicago"
        if "tz" in cls.env.company._fields:
            cls.env.company.tz = "UTC"  # as it is when nobody ever set it: everything has to work with the people's own zone
        cls.dana, cls.owen, cls.theo = (
            new_test_user(
                cls.env, f"{name}@juniperlane.example", groups, name=f"{name.title()} Test", email=f"{name}@juniperlane.example",
                tz="America/Chicago", notification_type="inbox")
            for name, groups in [("dana", "base.group_user,easy_supplies.group_buyer"), ("owen", "base.group_user"), ("theo", "base.group_user")])
        cls.env.ref("base.user_admin").group_ids = [Command.unlink(cls.env.ref("easy_supplies.group_buyer").id)]  # so that only Dana orders
        cls.main = cls.env["stock.warehouse"].search([("company_id", "=", cls.env.company.id)], limit=1).lot_stock_id
        cls.shed, cls.office = cls.env["stock.location"].create([
            {"name": name, "location_id": cls.main.id, "is_supply_place": True} for name in ("Potting shed", "Office")])
        cls.bag = cls.env["uom.uom"].create({"name": "Bag"})
        cls.box = cls.env["uom.uom"].create({"name": "Box"})
        cls.pallet = cls.env["uom.uom"].create({"name": "Pallet of 6", "relative_factor": 6, "relative_uom_id": cls.bag.id})
        cls.store = cls.env["res.partner"].create({"name": "Garden Supply", "is_company": True, "email": "orders@gardensupply.example"})
        cls.soil = cls.supply("Potting soil", cls.bag, cls.shed, price=12.5)
        cls.gloves = cls.supply("Gloves", cls.box, cls.shed)
        cls.page = cls.env["easy.supplies"]

    @classmethod
    def supply(cls, name, unit, place, price=0, **values):
        values.setdefault("is_supply", True)
        sellers = [Command.create({"partner_id": cls.store.id, "price": price, "delay": 3})] if price else []
        return cls.env["product.product"].create({
            "name": name, "type": "consu", "is_storable": True, "sale_ok": False, "uom_id": unit.id, "supply_place_id": place and place.id,
            "seller_ids": sellers, **values})

    def count(self, product, number, ago=0, who=None, place=None):
        """Somebody counted this, so many days ago."""
        with freeze_time(fields.Datetime.now() - timedelta(days=ago)):
            return self.page.with_user(who or self.owen).supplies_count([{"supply": product.id, "place": (place or self.shed).id, "count": number}])

    def row(self, product, who=None, store=None):
        """What the page says about it. With a store: after somebody chose that one for it."""
        elsewhere = {str(product.id): store} if store else {}
        return next(row for row in self.page.with_user(who or self.dana).supplies_page(elsewhere)["supplies"] if row["id"] == product.id)

    def books(self, product, place=None):
        return sum(self.env["stock.quant"].search([("product_id", "=", product.id), ("location_id", "child_of", (place or self.main).id)]).mapped("quantity"))

    def order(self, product=None, quantity=4, who=None, **values):
        """Dana orders something on the page."""
        product = product or self.soil
        buy = self.row(product)["buy"]
        line = {
            "supply": product.id, "quantity": quantity, "unit": values.pop("unit", buy["unit_id"]), "known": [],
            **{key: values.pop(key) for key in ("price", "typed", "known") if key in values}}
        line.setdefault("typed", "price" in line)
        answer = self.page.with_user(who or self.dana).supplies_order(values.pop("store", self.store.id), [line], **values)
        return self.env["purchase.order"].browse(answer["id"])

    def here(self, order, *came, rest="later", who=None):
        """So many of each line came."""
        lines = next(one for one in self.page.with_user(self.owen).supplies_page()["orders"] if one["id"] == order.id)["lines"]
        self.page.with_user(who or self.owen).supplies_here(
            order.id, [{"line": line["id"], "came": number, "expected": line["expected"]} for line, number in zip(lines, came, strict=True)], rest)

    def heard(self, person):
        """The subjects of all messages this person got, the oldest first."""
        notifications = self.env["mail.notification"].sudo().search([("res_partner_id", "=", person.partner_id.id)], order="id")
        return notifications.mail_message_id.sorted("id").mapped("subject")

    def photo(self, kind="JPEG"):
        out = io.BytesIO()
        Image.new("RGB", (60, 40), "teal").save(out, kind)
        return base64.b64encode(out.getvalue()).decode()
