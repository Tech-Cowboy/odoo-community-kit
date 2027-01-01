"""Stores are the vendors in Odoo, and their prices are Odoo's own list of vendor prices. New is only how often you order there."""
from math import ceil

from odoo import api, fields, models
from odoo.tools.sql import escape_like_value

EVERY = 14  # days until the next order, when a store says nothing else


class ResPartner(models.Model):
    _inherit = "res.partner"

    supply_every = fields.Integer("Order Supplies Every", company_dependent=True, help="Days until you order here again. What is proposed lasts until then.")
    supply_lead = fields.Integer(
        "Supplies Are Here After", company_dependent=True, help="Days from the order until it's here. Empty: the lead time in the vendor's price list.")


class EasySupplies(models.AbstractModel):
    _inherit = "easy.supplies"

    @api.model
    def _seller(self, product, store=None):
        """The line in Odoo's vendor prices to buy this with: at this store, or at the first one in the list.

        Some stores have prices in steps. The smallest step counts, or the page would propose 100 because that is where the best price begins."""
        sellers = product.with_company(self.env.company)._get_filtered_sellers(partner_id=store or False, quantity=None, date=self._today())
        return sellers.filtered(lambda seller: seller.partner_id == sellers[0].partner_id).sorted("min_qty")[:1]

    @api.model
    def _where(self, product, store=None):
        """The store, and its line in the vendor prices if it has one for this. Without a store it is the usual one: the first in the list, or the
        one of the last order when nobody has written a price down yet. An empty store is one that isn't in Odoo yet."""
        if store is None:
            seller = self._seller(product)
            store = seller.partner_id or self._last_line(product).order_id.partner_id.filtered("active")
        else:
            seller = self._seller(product, store) if store else self.env["product.supplierinfo"].sudo()
        return store.with_company(self.env.company), seller

    @api.model
    def _lead(self, store, seller):
        """Days until it's here."""
        return store.supply_lead or seller.delay or 1

    @api.model
    def _price_there(self, store, seller):
        """What one costs there, in the currency of that store. 0 when nobody has written it down."""
        currency = store.property_purchase_currency_id or self.env.company.currency_id
        price = seller.price * (1 - seller.discount / 100)
        return currency, seller.currency_id._convert(price, currency, self.env.company, self._today(), round=False) if seller else 0

    @api.model
    def _to_buy(self, product, one, store=None):
        """How many to get, so that it lasts until the order after this one is here, and a few days longer. In whole units of the store: a box, a pallet.

        Everything here depends on the store: the price, the unit, and when it comes. So for another one than usual, the page asks again."""
        store, seller = self._where(product, store)
        unit, lead = seller.uom_id or product.uom_id, self._lead(store, seller)
        inside = unit._compute_quantity(1, product.uom_id, round=False) or 1  # so many bags are in one of them
        every, per_day = store.supply_every or EVERY, one["pace"].per_day
        until_then = max(per_day * (every + lead + one["soon"]), per_day * every + product.supply_low_at)
        # When nobody knows how long one lasts: as many as last time.
        missing = (until_then - one["all"] if until_then else self._last_line(product).product_uom_qty) / inside
        currency, price = self._price_there(store, seller)
        return {
            "store": store.id, "store_name": store.name or "", "every": every, "lead": lead, "unit_id": unit.id, "inside": inside,
            "unit": self._unit_word(unit.name), "units": self._unit_word(unit.name, 2), "quantity": max(ceil(round(missing, 2)), ceil(seller.min_qty), 1),
            "price": round(price, 4), "currency": currency.id, "drafts": one["drafts"],
        }

    @api.model
    def _last_line(self, product):
        """The last time it was ordered."""
        return self.env["purchase.order.line"].sudo().search([
            ("product_id", "=", product.id), ("company_id", "=", self.env.company.id), ("order_id.state", "=", "purchase")], order="id desc", limit=1)

    @api.model
    def _find_store(self, store, name=""):
        """The store that was chosen, or the one with this name. In a price list, a store can also be a person who belongs to a company."""
        stores = self.env["res.partner"].sudo().with_company(self.env.company)
        mine = ["|", ("company_id", "=", False), ("company_id", "parent_of", self.env.company.id)]
        name = (name or "").strip()[:100]
        return stores.search([("id", "=", int(store or 0)), *mine]) or (
            stores.search([("name", "=ilike", escape_like_value(name)), ("parent_id", "=", False), *mine], limit=1) if name else stores)

    # ---- for whoever orders --------------------------------------------------------------------------------------------------------------------

    @api.model
    def supplies_stores(self, text=""):
        """Stores to choose from: those where something was bought before come first."""
        self = self._safe()
        self._only_buyers()
        stores = self.env["res.partner"].search([("name", "ilike", (text or "").strip()), ("parent_id", "=", False)], order="supplier_rank desc, name", limit=8)
        return [{"id": store.id, "name": store.name} for store in stores]

    @api.model
    def supplies_rhythm(self, store, every=None, lead=None):
        """How often you order at this store, and how long it takes until it's here."""
        self = self._safe()
        self._only_buyers()
        store = self._find_store(store)
        days = {name: min(max(int(self._typed(value)), 1), 365) for name, value in (("supply_every", every), ("supply_lead", lead)) if value is not None}
        store.write(days)
        self._changed()
