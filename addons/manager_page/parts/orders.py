"""What is bought: prices to say yes to, and deliveries that didn't come, from Odoo's Purchase."""
from odoo import _, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain
from odoo.tools import SQL


class Orders(models.AbstractModel):
    _name = "manager.part.orders"
    _inherit = "manager.part"
    _description = "Orders to confirm"
    _waits_in, _area, _urgent, _icon, _first = "purchase.order", "manager_page.area_orders", 20, "shopping_cart", "date_order, id"

    def _title(self):
        return _("Orders to confirm")

    def _may(self):
        """Buyers. Whoever keeps the books may change orders in Odoo too, but it isn't up to them what is bought."""
        return super()._may() and self.env.user.has_group("purchase.group_purchase_user")

    def _waiting(self):
        """Above a certain amount, only some people may say yes."""
        states = ["draft", "sent", "to approve"] if self.env.user.has_group("purchase.group_purchase_manager") else ["draft", "sent"]
        return [("state", "in", states)]

    def _with_it(self, order):
        """Who changes only a line, like how much of it came, doesn't always change the order."""
        return order.order_line

    def _what(self, order):
        return self._words(order.order_line.filtered(lambda line: not line.display_type and line.product_qty))

    def _words(self, lines):
        """What isn't here yet. Of an order that waits for a yes, that is all of it."""
        words = ", ".join(f"{line.product_qty - line.qty_received:g} {line.product_id.name or line.name.splitlines()[0]}" for line in lines[:2])
        return words + (_(" and %s more", len(lines) - 2) if len(lines) > 2 else "")

    def _row(self, order):
        who, day = order.user_id.name or order.create_uid.name, self._ago(order.create_date)
        return {"title": order.partner_id.name, "day": str(self._day_of(order.create_date)), "text": self._what(order) or _("Nothing on it yet"),
                "side": order.currency_id.format(order.amount_total), "chips": [_("%(who)s wrote it %(day)s", who=who, day=day)]}

    def _buttons(self, order):
        amount = order.currency_id.format(order.amount_total)
        drop = {"name": "drop", "label": _("Not needed")}
        if self._for_a_customer(order):
            drop.update(ask="sure", head=_("Cancel %s?", order.name), send=_("Yes, cancel it"),
                        help=_("It was written for something that a customer ordered. Their delivery can change with it, and that can't be undone here."))
        if not order.order_line:
            return [drop]
        return [{"name": "confirm", "label": _("Confirm"), "ask": "sure", "head": _("Order this for %s?", amount), "send": _("Yes, order it"),
                 "help": _("%(who)s: %(what)s. This can't be undone here.", who=order.partner_id.name, what=self._what(order))}, drop]

    def _do_confirm(self, order, given):
        """No Undo: from now on it's a promise. The word in the context comes from Odoo's own button: where a company wants a cost center on
        every order, it is asked for here too."""
        if order.state == "to approve":
            order.button_approve()
        else:
            order.with_context(validate_analytic=True).button_confirm()
        if order.state == "purchase":
            return _("Confirmed: %s.", order.name)
        if order.state == "to approve":
            return _("Your yes is in. Above this amount, a purchase manager has to approve it as well.")
        # Odoo didn't send it off: something else (an alternative to compare, a question of its own) is in the way. Don't pretend it's done.
        raise UserError(_("Odoo has a question about this order. Please open it in Odoo to finish it."))

    def _for_a_customer(self, order):
        """Odoo writes orders for what was sold too. When it cancels one of those, it also cancels or changes what goes out to the customer."""
        links = [name for name in ("move_dest_ids", "sale_line_id") if name in order.order_line._fields]
        return any(line[name] for line in order.order_line for name in links)

    def _do_drop(self, order, given):
        """No Undo where more than the order changes."""
        before, say = order.state, _("Cancelled: %(what)s from %(who)s.", what=order.name, who=order.partner_id.name)
        alone = not self._for_a_customer(order)
        order.button_cancel()
        return (say, before) if alone else say

    def _undo_drop(self, order, before):
        """Odoo's own button makes a draft of it. But it may have been sent already, or had the first of two yeses."""
        order.button_draft()
        order.state = before

    def _now(self, order):
        return _("Confirmed") if order.state == "purchase" else super()._now(order)


class Deliveries(models.AbstractModel):
    _name = "manager.part.deliveries"
    _inherit = "manager.part.orders"
    _description = "Deliveries that are late"
    _waits_in, _area, _urgent, _icon, _first = "purchase.order", "manager_page.area_orders", 10, "local_shipping", "date_planned, id"

    def _title(self):
        return _("Deliveries that are late")

    def _missing(self, more=()):
        """The lines of orders that aren't all here yet. An order can come in parts, on different days."""
        behind = Domain.custom(to_sql=lambda line: SQL("%s < %s", line.qty_received, line.product_qty))
        return self.env["purchase.order.line"].search(Domain([("order_id.state", "=", "purchase"), *more]) & behind, order="date_planned, id")

    def _waiting(self):
        """Odoo calls an order late by its first day, and as long as anything is missing. So one that comes in two parts would be late as soon as
        the first part is here. Only what should be here by now is late."""
        return [("state", "=", "purchase"), ("order_line", "in", self._missing([("date_planned", "<=", fields.Datetime.now())]).ids)]

    def _late_lines(self, order):
        now = fields.Datetime.now()
        return order.order_line.filtered(
            lambda line: line.date_planned and line.date_planned <= now and line.qty_received < line.product_qty).sorted("date_planned")

    def _row(self, order):
        lines = self._late_lines(order)
        day = lines[0].date_planned
        return {"title": order.partner_id.name, "day": str(self._day_of(day)), "text": self._words(lines), "late": self._late(day), "chips": [order.name]}

    def _buttons(self, order):
        """With Odoo's Inventory, what came is counted there. Then only the day can be answered here."""
        came = [{"name": "came", "label": _("It's here"), "many": _("Deliveries that are here: %(count)s.")}] if order.show_receive_button else []
        return came + ([] if order.locked else [{"name": "tomorrow", "label": _("Tomorrow"), "many": _("Expected tomorrow now: %(count)s.")}])

    def _do_came(self, order, given):
        """Odoo's own button writes down that all of it is here, as much as was ordered. When another part comes later, or more came of
        something, only the lines that are due are filled in."""
        lines = self._late_lines(order)
        before = {line.id: line.qty_received for line in lines}
        if all(line in lines or line.qty_received == line.product_qty for line in order.order_line):
            order.action_receive()
        else:
            for line in lines:
                line.qty_received = line.product_qty
        if all(line.qty_received >= line.product_qty for line in order.order_line):
            return _("Good. All of %s is here.", order.name), before
        return _("Good. This part of %s is here.", order.name), before

    def _undo_came(self, order, before):
        for line in order.order_line.filtered(lambda line: str(line.id) in before):
            line.qty_received = before[str(line.id)]

    def _do_tomorrow(self, order, given):
        """Only what is late moves. What comes on another day keeps it."""
        lines = self._late_lines(order)
        before = {line.id: line.date_planned for line in lines}
        lines.date_planned = self._tomorrow(lines[0].date_planned)
        return _("Expected tomorrow now: %s.", order.partner_id.name), before

    def _undo_tomorrow(self, order, before):
        for line in order.order_line.filtered(lambda line: str(line.id) in before):
            line.date_planned = before[str(line.id)]

    def _now(self, order):
        if order.state != "purchase":
            return super()._now(order)
        missing = order.order_line.filtered(lambda line: line.date_planned and line.qty_received < line.product_qty)
        return _("Expected %s now", self._day(min(missing.mapped("date_planned")))) if missing else _("It's here")
