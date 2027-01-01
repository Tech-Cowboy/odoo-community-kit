""""It's here": what really came goes onto the shelf in Odoo's books, and the rest stays on its way or is called off."""
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError


class StockMove(models.Model):
    _inherit = "stock.move"

    def _action_done(self, cancel_backorder=False):
        """Also when somebody takes it in on Odoo's own pages: whoever said that it runs low hears that it's here."""
        done = super()._action_done(cancel_backorder=cancel_backorder)
        supplies = done.sudo().filtered("product_id.is_supply")
        came = supplies.filtered(lambda move: move.location_usage == "supplier" and move.location_dest_usage == "internal" and move.quantity > 0)
        for company, moves in came.grouped("company_id").items():
            self.env["easy.supply.report"].with_company(company)._came(moves)
        if supplies:
            self.env["easy.supplies"]._changed()
        return done

    def _action_cancel(self):
        """A receipt called off on Odoo's own pages: if nothing else is on its way, the supply runs low again, like the page's "not coming"."""
        coming = self.sudo().filtered(
            lambda move: move.product_id.is_supply and move.location_usage == "supplier" and move.location_dest_usage == "internal")
        result = super()._action_cancel()
        for company, moves in coming.grouped("company_id").items():
            self.env["easy.supply.report"].with_company(company)._not_coming(moves.product_id)
        if coming:
            self.env["easy.supplies"]._changed()
        return result


class EasySupplies(models.AbstractModel):
    _inherit = "easy.supplies"

    @api.model
    def _find_order(self, order):
        """An order with supplies that is still on its way, in this company."""
        found = self.env["purchase.order"].sudo().with_company(self.env.company).search([
            ("id", "=", int(order or 0)), ("company_id", "=", self.env.company.id),
            ("state", "in", ("to approve", "purchase")), ("order_line.product_id.is_supply", "=", True)])
        if not found:
            raise UserError(self.env._("This order is not on its way any more. Please look at the list again."))
        return found

    @api.model
    def _open_moves(self, line):
        return line.move_ids.filtered(lambda move: move.state not in ("done", "cancel") and move.location_usage == "supplier").sorted("id")

    @api.model
    def _expected(self, line):
        """How many are still to come, in the unit of the order: 2 boxes, not 200 gloves."""
        if line.order_id.state != "purchase":
            return line.product_qty
        return line.uom_id.round(sum(move.uom_id._compute_quantity(move.product_uom_qty, line.uom_id, round=False) for move in self._open_moves(line)))

    @api.model
    def _on_the_way(self, products, buyer):
        """The orders behind what is on its way. Everybody sees what comes and when, only whoever orders sees what it costs."""
        orders = self.env["purchase.order"].sudo().search([
            ("company_id", "=", self.env.company.id), ("state", "in", ("to approve", "purchase")), ("order_line.product_id", "in", products.ids),
            "|", ("receipt_status", "in", (False, "pending", "partial")), ("state", "=", "to approve")], order="date_planned, id")
        today, found = self._today(), []
        for order in orders:
            lines = [{
                "id": line.id, "supply": line.product_id.id, "name": line.product_id.display_name, "expected": self._expected(line), "got": line.qty_received,
                "unit": self._unit_word(line.uom_id.name), "units": self._unit_word(line.uom_id.name, 2),
                "place": line.product_id._shelf()._supply_name() if line.product_id._shelf() else "",
            } for line in order.order_line if line.product_id in products and self._expected(line) > 0]
            if lines:
                day = min(self._day_of(self._due(line)) for line in order.order_line.browse([line["id"] for line in lines]))
                found.append({
                    "id": order.id, "name": order.name, "store": order.partner_id.name, "who": order.user_id.name or "", "lines": lines,
                    "day": fields.Date.to_string(day), "late": day < today, "approval": order.state == "to approve",
                    **({"total": order.amount_untaxed, "currency": order.currency_id.id} if buyer else {}),
                })
        return found

    @api.model
    def _due(self, line):
        return min(self._open_moves(line).mapped("date"), default=line.date_planned)

    @api.model
    def supplies_here(self, order, lines, rest="later"):
        """Something came. lines: [{"line": 5, "came": 4, "expected": 6}]. rest: what is missing comes "later", or "never".

        "expected" is what the page showed. If it is something else by now, somebody else has just taken it in, and nothing is booked twice.
        Whoever unpacks a box can say that the rest of it isn't coming. That something isn't coming at all, only whoever orders can say."""
        self = self._safe()
        self._only_counters()
        order = self._find_order(order)
        self._lock(order.order_line.product_id.filtered("is_supply"))
        if order.state != "purchase":
            raise UserError(self.env._("This order still has to be approved in Purchase."))
        if rest == "never" and not self._may_order() and not all(self._quantity(one["came"]) for one in lines):
            raise AccessError(self.env._("Only people with the tick “Orders supplies” can say that something isn't coming at all. Please choose “Comes later”."))
        said = {}  # {line of the order: how many came}
        for one in lines:
            line = order.order_line.filtered(lambda line, number=int(one["line"]): line.id == number and line.product_id.is_supply)
            if not line or line.uom_id.compare(self._expected(line), self._quantity(one["expected"])):
                raise UserError(self.env._("Somebody has just taken in something from this order. Please look at it again."))
            said[line] = self._quantity(one["came"])
        self._on_a_receipt_of_their_own(said)
        came = self.env["stock.move"].sudo()
        for line, number in said.items():
            came |= self._take(line, number)
        if not came and rest != "never":
            raise UserError(self.env._("Please say how many came."))
        for picking in came.picking_id:
            # Without asking: what is missing goes on a new receipt. Whether that one is called off is decided below.
            if picking.with_context(skip_backorder=True, skip_sms=True).button_validate() is not True and picking.state != "done":
                raise UserError(self.env._("Odoo has a question about this delivery. Please take it in on the page Inventory: %s", picking.name))
        if rest == "never":
            self._call_off(order, order.order_line.browse([line.id for line in said]))
        self._changed()

    @api.model
    def _on_a_receipt_of_their_own(self, said):
        """What you sell can be on the same receipt, and somebody in Inventory may be in the middle of it. To complete that receipt would book
        their half-done work. So what came leaves it first, and everything nobody spoke about here stays exactly as it was."""
        moves = self._open_moves(self.env["purchase.order.line"].sudo().browse([line.id for line in said]))
        for receipt, here in moves.filtered(lambda move: said[move.purchase_line_id]).grouped("picking_id").items():
            if receipt.move_ids.filtered(lambda move: move.state not in ("done", "cancel")) - moves:
                own = receipt._create_backorder_picking()
                here.write({"picking_id": own.id, "picked": False})
                here.move_line_ids.picking_id = own

    @api.model
    def _take(self, line, came):
        """Writes what came on the receipts of this line, the oldest first, and where it goes. Returns those where something came."""
        moves, taken = self._open_moves(line), self.env["stock.move"].sudo()
        shelf = line.product_id.with_company(line.company_id)._shelf()
        for move in moves:
            wanted = move.uom_id._compute_quantity(move.product_uom_qty, line.uom_id, round=False)
            here = came if move == moves[-1] else min(came, wanted)
            came -= here
            if shelf and not shelf._child_of(move.location_dest_id):  # a warehouse with a room for what comes in: it goes straight to the shelf
                move.location_dest_id = shelf
            move.quantity = line.uom_id._compute_quantity(here, move.uom_id, rounding_method="HALF-UP")
            move.picked = here > 0
            if here > 0:
                if shelf:
                    move.move_line_ids.location_dest_id = shelf
                taken |= move
        return taken
