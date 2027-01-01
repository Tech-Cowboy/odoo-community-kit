"""How things are right now, for all supplies at once: how many are left, how long they last, and what is on its way.

This only reads Odoo's own books. It is asked with the rights of the system, so what leaves this file goes through page.py."""
from collections import defaultdict
from datetime import datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from odoo import api, fields, models
from odoo.tools import SQL

from .pace import NOBODY_KNOWS, Event, Pace, left_today, pace_from_counts, pace_from_deliveries

A_YEAR = 365
SOON = 7  # days: without a setting, a supply runs low when it is gone within a week after a new one could be here
ORDERED = ("to approve", "purchase")
UTC = ZoneInfo("UTC")


@lru_cache
def zone_called(name):
    """Odoo reads the file of a time zone again whenever somebody asks for it, and for a long list that is thousands of times."""
    return ZoneInfo(name)


class EasySupplies(models.AbstractModel):
    _inherit = "easy.supplies"

    # ---- the clock on the wall --------------------------------------------------------------------------------------------------------------

    @api.model
    def _zone(self):
        """The time zone of the company. In a new Odoo it is UTC because nobody ever chose it, so then the one of whoever looks counts."""
        company = self.env.company
        zone = company.tz if "tz" in company._fields else False
        return zone_called(zone if zone and zone != "UTC" else self.env.user.tz or "UTC")

    @api.model
    def _day_of(self, moment):
        return moment.replace(tzinfo=UTC).astimezone(self._zone()).date()

    @api.model
    def _today(self):
        return self._day_of(fields.Datetime.now())

    @api.model
    def _noon(self, day):
        """Noon on this day, as Odoo keeps it. Noon, because it is the same day everywhere people are likely to look from."""
        return datetime.combine(day, time(12), self._zone()).astimezone(UTC).replace(tzinfo=None)

    # ---- Odoo's books ------------------------------------------------------------------------------------------------------------------------

    @api.model
    def _supplies(self, more=()):
        """All supplies of this company, also those that belong to every company, or to the one that this one is a branch of."""
        domain = [("is_supply", "=", True), "|", ("company_id", "=", False), ("company_id", "parent_of", self.env.company.id), *more]
        return self.env["product.product"].sudo().with_company(self.env.company).search(domain, order="name, id")

    @api.model
    def _books(self, products):
        """{product: {place: how many}}, where there are any or where somebody counted that there are none."""
        books = defaultdict(dict)
        places = [("location_id.usage", "=", "internal"), ("company_id", "=", self.env.company.id), ("product_id", "in", products.ids)]
        for product, place, quantity in self.env["stock.quant"].sudo()._read_group(places, ["product_id", "location_id"], ["quantity:sum"]):
            books[product.id][place.id] = quantity
        return books

    @api.model
    def _events(self, products):
        """What happened to these products in the last year, and when each place was counted first and last, however long ago that is."""
        self.env.flush_all()
        lines = SQL(
            """FROM stock_move_line line JOIN stock_move move ON move.id = line.move_id
               JOIN stock_location source ON source.id = line.location_id JOIN stock_location target ON target.id = line.location_dest_id
               WHERE line.state = 'done' AND line.product_id IN %s AND line.company_id = %s
               AND (source.usage = 'internal') <> (target.usage = 'internal')""", tuple(products.ids) or (0,), self.env.company.id)
        where = SQL("CASE WHEN target.usage = 'internal' THEN target.id ELSE source.id END")
        self.env.cr.execute(SQL("SELECT line.product_id, %s, MIN(line.date), MAX(line.date) %s AND move.is_inventory GROUP BY 1, 2", where, lines))
        counted = defaultdict(dict)
        for product, place, first, last in self.env.cr.fetchall():
            counted[product][place] = (first, last)
        self.env.cr.execute(SQL(
            """SELECT line.product_id, line.date, %s, CASE WHEN target.usage = 'internal' THEN 1 ELSE -1 END * line.quantity_product_uom,
                      CASE WHEN move.is_inventory THEN 'count' WHEN target.usage = 'internal' THEN 'came'
                           WHEN move.is_scrap OR target.usage = 'supplier' THEN 'gone' ELSE 'used' END
               %s AND line.date > %s ORDER BY line.date, line.id""", where, lines, fields.Datetime.now() - timedelta(days=A_YEAR)))
        events = defaultdict(list)
        for product, when, place, change, kind in self.env.cr.fetchall():
            events[product].append(Event(when, self._day_of(when), place, float(change), kind))
        return events, counted

    @api.model
    def _pace(self, product, events, counted, left):
        learned = pace_from_counts(events, {place: first for place, (first, _last) in counted.items()}, left) or pace_from_deliveries(events)
        if learned:
            return learned
        return Pace(1 / product.supply_days, "guess", 0, None) if product.supply_days > 0 else NOBODY_KNOWS

    @api.model
    def _coming(self, products):
        """{product: [what is on its way, the next one first]}, and the same for orders that are only a draft in Purchase."""
        lines = self.env["purchase.order.line"].sudo().search([
            ("product_id", "in", products.ids), ("company_id", "=", self.env.company.id), ("order_id.state", "in", ("draft", "sent", *ORDERED))])
        coming, drafts = defaultdict(list), defaultdict(list)
        today = self._today()
        for line in lines:
            order, unit = line.order_id, line.product_id.uom_id
            if order.state == "purchase":
                moves = line.move_ids.filtered(lambda move: move.state not in ("done", "cancel") and move.location_usage == "supplier")
                quantity, when = sum(moves.mapped("product_qty")), min(moves.mapped("date"), default=line.date_planned)
            else:
                quantity, when = line.product_uom_qty, line.date_planned or order.date_order
            if unit.compare(quantity, 0) > 0:
                day = self._day_of(when)
                (coming if order.state in ORDERED else drafts)[line.product_id.id].append({
                    "line": line.id, "order": order.id, "name": order.name, "store": order.partner_id.name, "quantity": quantity,
                    "amount": self._amount(quantity, unit.name), "day": fields.Date.to_string(day), "late": day < today,
                    "approval": order.state == "to approve",
                    "who": order.user_id.name or "",
                })
        for each in (*coming.values(), *drafts.values()):
            each.sort(key=lambda one: one["day"])
        return coming, drafts

    # ---- all of it together ----------------------------------------------------------------------------------------------------------------------

    @api.model
    def _stock(self, products):
        """{product id: how things are}. What is left is an estimate as soon as some days have passed since the last count."""
        now = fields.Datetime.now()
        books, (events, counted), (coming, drafts) = self._books(products), self._events(products), self._coming(products)
        soon = self.env["ir.config_parameter"].sudo().get_int("easy_supplies.soon", SOON)
        stock = {}
        for product in products:
            mine, counts = events[product.id], counted[product.id]
            pace = self._pace(product, mine, counts, sum(books[product.id].values()))
            here = {place: quantity for place, quantity in books[product.id].items() if not product.uom_id.is_zero(quantity) or place in counts}
            total = sum(quantity for quantity in here.values() if quantity > 0)
            left = {}
            for place, quantity in here.items():
                last_count = counts[place][1] if place in counts else None
                share = max(quantity, 0) / total if total else 0
                left[place] = left_today(quantity, [event for event in mine if event.place == place], last_count, pace.per_day * share, now)
            stock[product.id] = one = {
                "known": bool(mine or counts), "books": here, "left": left, "all": sum(left.values()), "pace": pace, "events": mine,
                "days": sum(left.values()) / pace.per_day if pace.per_day and (mine or counts) else None,
                "started": {place: first for place, (first, _last) in counts.items()}, "counted": {place: last for place, (_first, last) in counts.items()},
                "coming": coming[product.id], "drafts": drafts[product.id], "lead": self._lead(*self._where(product)), "soon": soon,
            }
            one["state"] = self._state(product, one)
        return stock

    @api.model
    def _state(self, product, one):
        """Where it stands on the page. What is ordered comes before everything else: then nobody has to do anything any more."""
        if one["coming"]:
            return "coming"
        if not one["known"]:
            return "unknown"
        if one["all"] <= 0.05:
            return "out"
        if product.supply_low_at and one["all"] <= product.supply_low_at:
            return "low"
        if one["days"] is None:  # nobody knows how long it lasts: then the last one is the sign
            return "low" if one["all"] <= 1 and not product.supply_low_at and one["pace"].how != "counts" else "enough"
        return "low" if int(one["days"]) <= one["lead"] + one["soon"] else "enough"  # whole days, as the page says them
