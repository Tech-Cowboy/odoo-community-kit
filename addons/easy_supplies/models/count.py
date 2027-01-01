"""Counting: walk along the shelf and say how many there are. It goes into Odoo's own books, as an inventory count like any other."""
from datetime import timedelta
from math import isfinite

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_round

MOST = 1000000


class EasySupplies(models.AbstractModel):
    _inherit = "easy.supplies"

    @api.model
    def _typed(self, number):
        """A number from the browser: not below zero, and nothing silly."""
        try:
            number = float(number)
        except (TypeError, ValueError):
            number = -1
        if not isfinite(number) or not 0 <= number < MOST:
            raise UserError(self.env._("Please give a number that is not below zero."))
        return number

    @api.model
    def _quantity(self, number):
        """How many, as exact as Odoo's books. So 0.0001 bags are none here as well."""
        return float_round(self._typed(number), precision_digits=self.env["decimal.precision"].precision_get("Product Unit"))

    @api.model
    def _place(self, product, place):
        """Where they were counted: a place where this supply is or belongs. Without one: its own place, or the only one where there are any.
        Nothing at all, when this company has no warehouse yet."""
        places, shelf = self.env["stock.location"].sudo(), product._shelf()
        here = places.browse(self._books(product)[product.id]) | shelf
        if place:
            found = places.search([("id", "=", int(place)), ("usage", "=", "internal"), ("company_id", "=", self.env.company.id)])
            if not found or not (found in here or found.is_supply_place):
                raise UserError(self.env._("“%s” is not kept at this place.", product.display_name))
            return found
        return shelf or here[:1] or places._main_place(self.env.company)

    @api.model
    def _clash(self, product, place, count, was):
        """What to ask when somebody else counted this shelf since the page showed "was", or something came in, and it isn't this number either."""
        now, unit = self._books(product)[product.id].get(place.id, 0), product.uom_id
        if was is None or not unit.compare(max(now, 0), self._quantity(was)) or not unit.compare(now, count):
            return False
        last = self._last_time(product, place)
        return {
            "supply": product.id, "place": place.id, "name": product.display_name, "count": count,
            "now": max(now, 0), "amount": self._amount(max(now, 0), unit.name),
            "who": last.create_uid.name or "", "when": fields.Datetime.to_string(last.date), "counted": last.move_id.is_inventory}

    @api.model
    def supplies_count(self, counts):
        """What was counted: [{"supply": 7, "place": 12, "count": 2.5, "was": 4}]. "was" is what the books said when the page was opened.

        If somebody else counted the same shelf since then and came to another number, or something came in, this one is not booked over it:
        it comes back with what they said. Everything else is saved."""
        self = self._safe()
        self._only_counters()
        products = self._supplies([("id", "in", [int(one["supply"]) for one in counts])])
        self._lock(products)
        quants, clashes, saved = self.env["stock.quant"].sudo(), [], 0
        for one in counts:
            product = products.filtered(lambda product, supply=int(one["supply"]): product.id == supply)
            if not product:  # taken off the list while somebody was counting
                continue
            place, count = self._place(product, one.get("place")), self._quantity(one["count"])
            if not place:
                self._needs_warehouse()
            clash = self._clash(product, place, count, one.get("was"))
            if clash:
                clashes.append(clash)
                continue
            quants |= self._counted(product, place, count)
            saved += 1
        self._book(quants)
        self._changed()
        return {"saved": saved, "clashes": clashes}

    @api.model
    def _last_time(self, product, place):
        return self.env["stock.move.line"].sudo().search([
            ("product_id", "=", product.id), ("state", "=", "done"), "|", ("location_id", "=", place.id), ("location_dest_id", "=", place.id),
        ], order="date desc, id desc", limit=1)

    @api.model
    def _counted(self, product, place, count):
        """Notes the count on Odoo's records for this shelf. There can be several, when something is packed or belongs to somebody else."""
        count = product.uom_id.round(count)
        here = [("product_id", "=", product.id), ("location_id", "=", place.id)]
        quants = self.env["stock.quant"].sudo().search(here, order="package_id desc, owner_id desc, id")
        now, last = sum(quants.mapped("quantity")), self._last_time(product, place)
        just_now = last.move_id.is_inventory and last.create_uid == self.env.user and last.date > fields.Datetime.now() - timedelta(minutes=2)
        if just_now and not product.uom_id.compare(now, count):
            return quants.browse()  # pressed twice
        quants = quants or quants.create({"product_id": product.id, "location_id": place.id, "company_id": self.env.company.id})
        missing = now - count
        for quant in quants:
            take = min(missing, max(quant.quantity, 0)) if missing > 0 and quant != quants[-1] else missing
            quant.inventory_quantity = quant.quantity - take
            missing -= take
        return quants

    @api.model
    def _book(self, quants):
        """The same as "Apply" in Odoo's Physical Inventory. A count that changes nothing is booked as well: "still two" says how long they last."""
        if quants:
            quants.with_context(inventory_name=self.env._("Counted on the Supplies page"))._apply_inventory()
