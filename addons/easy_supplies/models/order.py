"""Ordering. "Ordered" writes a purchase order into Odoo, and nothing else: no store ever gets a message from here."""
from odoo import Command, api, fields, models
from odoo.exceptions import UserError


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    def button_approve(self, force=False):
        result = super().button_approve(force=force)
        lines = self.sudo().filtered(lambda order: order.state == "purchase").order_line.filtered("product_id.is_supply")
        for company, ordered in lines.grouped("company_id").items():  # also when it was written in Purchase
            ordered.product_id.with_company(company).supply_told_on = False  # the morning message speaks up again if this order is late
            self.env["easy.supply.report"].with_company(company)._ordered(ordered)
            self.env["easy.supplies"]._changed()
        return result

    def button_cancel(self):
        """Cancelled in Purchase: whoever said that it runs low hears nothing more about an order that isn't coming. If nothing else is on
        its way, it goes back on the list, and the morning message and the page show it again."""
        result = super().button_cancel()
        for company, orders in self.sudo().grouped("company_id").items():
            products = orders.order_line.filtered("product_id.is_supply").product_id
            if products:
                self.env["easy.supply.report"].with_company(company)._not_coming(products)
                self.env["easy.supplies"].with_company(company)._changed()
        return result


class EasySupplies(models.AbstractModel):
    _inherit = "easy.supplies"

    @api.model
    def supplies_order(self, store, lines, day=False, store_name=""):
        """Somebody ordered this at the store, or is standing in it.

        lines: [{"supply": 7, "quantity": 3, "unit": 1, "price": 9.5, "typed": True, "known": [12]}]
        "price" is what the page showed, and nothing else is ordered. "typed": somebody wrote it there, so it is kept for the next time.
        "known" are the orders on their way that the page showed for this supply. If there is another one by now, somebody was faster."""
        self = self._safe()
        self._only_buyers()
        company = self.env.company
        products = self._supplies([("id", "in", [int(one["supply"]) for one in lines])])
        self._lock(products)
        self._needs_warehouse()
        if not lines or len(products) != len(lines):
            raise UserError(self.env._("There is nothing to order here any more. Please look at the list again."))
        coming, _drafts = self._coming(products)
        for one in lines:
            new = [order for order in coming[int(one["supply"])] if order["line"] not in one.get("known", [])]
            if new:
                raise UserError(self.env._(
                    "%(who)s has just ordered “%(name)s” (%(order)s). Please look at the list again.",
                    who=new[0]["who"], name=products.browse(int(one["supply"])).display_name, order=new[0]["name"]))
        partner = self._store(store, store_name)
        day = fields.Date.to_date(day) or fields.Date.add(self._today(), days=max(self._lead(*self._where(product, partner)) for product in products))
        order = self.env["purchase.order"].sudo().with_company(company).create({
            "partner_id": partner.id, "company_id": company.id, "user_id": self.env.uid, "origin": self.env._("Supplies"),
            "currency_id": (partner.property_purchase_currency_id or company.currency_id).id,
            "order_line": [Command.create(self._order_line(products.browse(int(one["supply"])), partner, one, day)) for one in lines],
        })
        order.receipt_reminder_email = False  # Odoo would write to the store some days before
        order.button_confirm()
        self._changed()
        return {
            "id": order.id, "name": order.name, "store": partner.name, "day": fields.Date.to_string(day), "count": len(lines),
            "approval": order.state == "to approve",
        }

    @api.model
    def _order_line(self, product, partner, one, day):
        (_store, seller), quantity = self._where(product, partner), self._quantity(one["quantity"])
        unit = seller.uom_id or product.uom_id
        if not quantity or int(one["unit"]) != unit.id:
            raise UserError(self.env._("Please look at “%s” again: how many, and in which unit?", product.display_name))
        price = self._price(product, partner, seller, one.get("price"), one.get("typed"))
        return {
            "product_id": product.id, "product_qty": unit.round(quantity), "uom_id": unit.id,
            "price_unit": price, "technical_price_unit": price, "discount": 0, "date_planned": self._noon(day),
        }

    @api.model
    def _price(self, product, partner, seller, shown, typed):
        """The price the page showed. If somebody typed it, it is kept in Odoo's vendor prices, so the next order knows it, and the store as well.
        0 only means that nobody knows the price: it is never kept.

        A store that is new for this supply goes to the end of its list: whoever bought it there once, and cheaper, still has the usual store."""
        currency, known = self._price_there(partner, seller)
        price = known if shown is None else self._typed(shown)
        if abs(price - known) < 0.0001:
            return known
        if not typed:
            raise UserError(self.env._("Somebody has just changed the price of “%s”. Please look at the list again.", product.display_name))
        if not price:
            return 0
        if not seller:
            template = product.product_tmpl_id
            seller.create({
                "partner_id": partner.id, "product_tmpl_id": template.id, "product_id": product.id if template.product_variant_count > 1 else False,
                "uom_id": product.uom_id.id, "price": price, "currency_id": currency.id, "company_id": self.env.company.id, "min_qty": 0,
                "delay": partner.supply_lead or 1, "sequence": max(template.sudo().seller_ids.mapped("sequence"), default=0) + 1})
        else:
            seller.write({"price": price, "discount": 0, "currency_id": currency.id})
        return price

    @api.model
    def _store(self, store, name):
        """The store that was chosen, or a new one with this name."""
        found, name = self._find_store(store, name), (name or "").strip()[:100]
        if not found and not name:
            raise UserError(self.env._("Please choose a store."))
        return found or found.create({"name": name, "is_company": True, "supplier_rank": 1})

    # ---- it takes longer, or never comes -------------------------------------------------------------------------------------------------------

    @api.model
    def supplies_another_day(self, order, day):
        """The store says it comes later, or sooner."""
        self = self._safe()
        self._only_buyers()
        order = self._find_order(order)
        lines = order.order_line.filtered(lambda line: line.product_id.is_supply and (self._open_moves(line) or order.state != "purchase"))
        lines.date_planned = self._noon(fields.Date.to_date(day))
        self._changed()

    @api.model
    def supplies_not_coming(self, order):
        """What hasn't come by now is not coming. The supplies are on the list again. Other things on the same order are left alone."""
        self = self._safe()
        self._only_buyers()
        order = self._find_order(order)
        lines = order.order_line.filtered("product_id.is_supply")
        self._lock(lines.product_id)
        self._call_off(order, lines)
        self._changed()

    @api.model
    def _call_off(self, order, lines):
        """What hasn't come of these lines isn't coming. When nothing else is on the order and nothing of it ever came, it is cancelled."""
        others = order.order_line.filtered(lambda line: not line.display_type) - lines
        if not others and not any(order.order_line.mapped("qty_received")):
            order.button_unlock()
            order.button_cancel()
        elif order.state != "purchase":  # nobody has approved it yet, so there is no receipt to call off
            lines.product_qty = 0
        else:
            lines.move_ids.filtered(lambda move: move.state not in ("done", "cancel"))._action_cancel()
        self.env["easy.supply.report"]._not_coming(lines.product_id)

    # ---- answers -----------------------------------------------------------------------------------------------------------------------------------

    @api.model
    def supplies_answer(self, report, text=""):
        """An answer instead of an order: "There are two more in the back." Whoever said that it runs low reads it."""
        self = self._safe()
        self._only_buyers()
        found = self.env["easy.supply.report"]._waiting().filtered(lambda one: one.id == int(report))
        if found:
            found.state = "closed"
            found._settle(self.env._("Answer"), (text or "").strip()[:200] or self.env._("Not needed right now."))
            self._changed()
