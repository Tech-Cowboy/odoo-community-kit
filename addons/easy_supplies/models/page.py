"""What the page reads, and what everybody may send: that something runs low.

A normal employee has no rights in Inventory and doesn't need any. The page looks things up with the rights of the system, but only what
is written out here. Prices are only in it for whoever may order."""
import base64

from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import format_date
from odoo.tools.image import ImageProcess

SHOWN = 12  # so many counts and deliveries are listed for one supply


class EasySupplies(models.AbstractModel):
    _inherit = "easy.supplies"

    # ---- who may do what ---------------------------------------------------------------------------------------------------------------------------

    @api.model
    def _only_employees(self):
        if not self.env.user._is_internal():  # customers can have a login too
            raise AccessError(self.env._("Only people who work here can see the supplies."))

    @api.model
    def _may_order(self):
        return self.env.user.has_group("easy_supplies.group_buyer")

    @api.model
    def _only_buyers(self):
        self._only_employees()
        if not self._may_order():
            raise AccessError(self.env._("Only people with the tick “Orders supplies” can do this."))

    @api.model
    def _may_count(self):
        return self._may_order() or self.env["ir.config_parameter"].sudo().get_bool("easy_supplies.everybody", True)

    @api.model
    def _only_counters(self):
        self._only_employees()
        if not self._may_count():
            raise AccessError(self.env._("Counting and taking deliveries in is only for people with the tick “Orders supplies” here."))

    @api.model
    def _supply(self, supply):
        """One supply by the number the browser sent: only if it is on the page of this company."""
        found = self._supplies([("id", "=", int(supply or 0))])
        if not found:
            raise UserError(self.env._("This is not on the list of supplies any more."))
        return found

    @api.model
    def _lock(self, products):
        """Two people can count the same shelf or order the same thing in the same second. Here the second one waits until the first one is done.
        Then a row has changed under their hands, and in that case Odoo runs the whole request again. So it sees the new numbers."""
        self.env.flush_all()
        self.env.cr.execute("UPDATE product_product SET write_date = write_date WHERE id IN %s", [tuple(sorted(products.ids)) or (0,)])
        self.env.invalidate_all()

    # ---- what the page shows -------------------------------------------------------------------------------------------------------------------------

    @api.model
    def supplies_page(self, elsewhere=None):
        """Everything on the page, in one go: the list stays usable when the connection doesn't.

        elsewhere: {"7": {"id": 12}}. Whoever orders wants to get supply 7 at store 12 this time. Or at one that isn't in Odoo yet: {"name": "Corner Hardware"}"""
        self = self._safe()
        self._only_employees()
        products, buyer = self._supplies(), self._may_order()
        stock = self._stock(products)
        elsewhere = {int(supply): self._find_store(store.get("id"), store.get("name")) for supply, store in (elsewhere or {}).items()} if buyer else {}
        reports = self.env["easy.supply.report"]._waiting()
        about = {report.product_id.id: report for report in reports if report.product_id}
        places = {place: self.env["stock.location"].sudo().browse(place)._supply_name()
                  for place in {*(place for one in stock.values() for place in one["books"]), *(product._shelf().id for product in products)} if place}
        return {
            "supplies": [self._row(product, stock[product.id], about.get(product.id), places, buyer, elsewhere.get(product.id)) for product in products],
            "orders": self._on_the_way(products, buyer),
            "asked": [report._for_page() for report in reports if not report.product_id and (buyer or self.env.user in report.user_ids)],
            "today": fields.Date.to_string(self._today()), "buyer": buyer, "counts": self._may_count(), "warehouse": self._has_warehouse(),
            "buyers": (self._buyers() - self.env.user).mapped("name"),
            "halves": self.env["decimal.precision"].precision_get("Product Unit") > 0,
        }

    @api.model
    def _row(self, product, one, report, places, buyer, store):
        unit, main = product.uom_id.name, product._shelf()
        state = "low" if report and one["state"] in ("enough", "unknown") else one["state"]
        here = {place: one["books"].get(place, 0) for place in {**one["books"], **({main.id: 0} if main else {})}}
        return {
            "id": product.id, "name": product.display_name, "kind": product.categ_id.name or "",
            "unit": self._unit_word(unit), "units": self._unit_word(unit, 2),
            "photo": bool(product.image_128), "version": product.write_date.timestamp(), "state": state, "short": one["state"] in ("out", "low"),
            "amount": self._left_in_words(product, one), "lasts": self._how_long(one["days"]) if one["days"] is not None and one["all"] > 0.05 else "",
            "days": one["days"], "left": one["all"], "per_day": one["pace"].per_day, "guess": one["pace"].how == "guess",
            "until": fields.Date.to_string(fields.Date.add(self._today(), days=min(int(one["days"]), 3650))) if one["days"] is not None else False,
            "places": sorted(({"id": place, "name": places[place], "books": max(quantity, 0), "left": self._rounded(one["left"].get(place, 0), quantity),
                               "counted": fields.Datetime.to_string(one["counted"].get(place)), "main": place == main.id}
                              for place, quantity in here.items()), key=lambda place: (not place["main"], place["name"])),
            "coming": one["coming"], "report": report._for_page() if report else False,
            **({"buy": self._to_buy(product, one, store)} if buyer else {}),
        }

    @api.model
    def _rounded(self, left, books):
        """An estimate is only good to half a bag, and to a whole one when there are many. Right after a count it is the count."""
        if abs(left - books) < 0.25:
            return max(books, 0)
        return round(left * 2) / 2 if left < 10 else float(round(left))

    @api.model
    def _left_in_words(self, product, one):
        """2 bags. Or "about 2 bags" when people have used some since the last count."""
        _ = self.env._
        if not one["known"]:
            return _("not counted yet")
        books, left = sum(max(quantity, 0) for quantity in one["books"].values()), one["all"]
        rounded = self._rounded(left, books)
        if left <= 0.05:
            return _("none left") if books <= 0 else _("probably none left")
        if not rounded:
            return _("hardly any left")
        amount = self._amount(rounded, product.uom_id.name)
        return amount if rounded == books else _("about %s", amount)

    @api.model
    def _in_words(self, product, one):
        """2 bags, about 9 days"""
        lasts = self._how_long(one["days"]) if one["days"] is not None and one["all"] > 0.05 else ""
        return ", ".join(part for part in (self._left_in_words(product, one), lasts) if part)

    @api.model
    def supplies_details(self, supply):
        """What opens when somebody scans a label or touches a supply: how long one lasts, how the page knows that, and what happened lately."""
        self = self._safe()
        self._only_employees()
        product = self._supply(supply)
        one = self._stock(product)[product.id]
        lines = self.env["stock.move.line"].sudo().search([
            ("product_id", "=", product.id), ("company_id", "=", self.env.company.id), ("state", "=", "done"),
            "|", ("location_id.usage", "=", "internal"), ("location_dest_id.usage", "=", "internal")], order="date desc, id desc", limit=SHOWN)
        level, curve = sum(one["books"].values()), []
        for event in reversed(one["events"]):  # from today back in time, because today is what Odoo's books know
            curve.append({"when": fields.Datetime.to_string(event.when), "level": max(level, 0), "change": event.change, "kind": event.kind})
            level -= event.change
        return {
            "id": product.id, "pace": self._pace_in_words(product, one["pace"]), "happened": [self._happened(product, line, one["started"]) for line in lines],
            "curve": curve[::-1],
        }

    @api.model
    def _pace_in_words(self, product, pace):
        """One bag lasts about 4 days. Learned from 6 counts since October 20. And if it is only a guess, it says so."""
        _, unit = self.env._, product.uom_id.name
        if not pace.how:
            return {"text": _("Not known yet."), "how": _("Count it again in a week or two, then the page knows how long one lasts.")}
        if not pace.per_day:
            text = _("Hardly anybody uses it.")
        elif pace.per_day <= 1:
            days = 1 / pace.per_day
            time = _("about %s days", self._number(round(days * 2) / 2)) if 1.25 <= days < 14 else self._how_long(days)
            text = _("One %(unit)s lasts %(time)s.", unit=self._unit_word(unit), time=time)
        else:
            text = _("About %s go in a week.", self._amount(round(pace.per_day * 7), unit))
        since = pace.since and format_date(self.env, pace.since, date_format="MMMM d")
        return {"text": text, "how": {
            "guess": _("That is a first guess. After a few counts the page knows better."),
            "counts": _("Learned from %(times)s counts since %(day)s.", times=pace.times, day=since),
            "deliveries": _("Learned from %(times)s deliveries since %(day)s. A count makes it more exact.", times=pace.times, day=since),
        }[pace.how], "guess": pace.how == "guess"}

    @api.model
    def _happened(self, product, line, started):
        """One line of the history: 3 used by the time somebody counted, 6 came. The first count of a place is only its start."""
        amount = self._amount(line.quantity_product_uom, product.uom_id.name)
        source, target = line.location_id, line.location_dest_id
        came = target.usage == "internal"
        place = target if came else source
        first = line.move_id.is_inventory and line.date <= started.get(place.id, line.date)
        kind = "moved" if source.usage == target.usage else "start" if first else "count" if line.move_id.is_inventory else "came" if came else "gone"
        return {"id": line.id, "kind": kind, "amount": amount, "more": came, "none": not line.quantity_product_uom, "place": place._supply_name(),
                "when": fields.Datetime.to_string(line.date), "who": (line.write_uid if kind == "came" else line.create_uid).name}

    # ---- everybody: it runs low ------------------------------------------------------------------------------------------------------------------------

    @api.model
    def supplies_report(self, supply=False, left=None, place=False, note="", photo=False, what="", was=None):
        """Somebody at the shelf says that it runs low. How many are left goes into Odoo's books as a count, if everybody may count here.

        "was" is the same as for a count: when somebody else counted in the meantime, whoever orders hears it all the same, but the number is not
        booked over the other one. It comes back as "clash", and the page asks."""
        self = self._safe()
        self._only_employees()
        note, what = (note or "").strip()[:200], (what or "").strip()[:100]
        product = self._supply(supply) if supply else self.env["product.product"]
        if not product and not what:
            raise UserError(self.env._("Please write what is missing."))
        picture, reports = self._photo_or_nothing(photo), self.env["easy.supply.report"]
        left, clash = self._quantity(left) if product and left is not None else None, False
        if product:
            self._lock(product)
            where = self._place(product, place) if left is not None and self._may_count() else False
            clash = self._clash(product, where, left, was) if where else False
            if where and not clash:
                self._book(self._counted(product, where, left))
        if product:
            known = reports._waiting(product)
        else:
            known = reports._waiting().filtered(lambda report: report.name.lower() == what.lower() and self.env.user in report.user_ids)
        values = {
            **({"left": self._amount(left, product.uom_id.name) if left else self.env._("none")} if left is not None else {}),
            **({"note": note} if note else {}), **({"photo_ids": [Command.create({"photo": picture, "user_id": self.env.uid})]} if picture else {}),
        }
        coming = self._coming(product)[0][product.id] if product else []
        if known:  # whoever orders knows about it. This person hears what becomes of it as well, and both notes stay.
            report = known[0]
            before = report.note or ""
            if note and before:
                values["note"] = before if note in before else f"{before} · {note}"[-500:]
            report.sudo().write({**values, "user_ids": [(4, self.env.uid)]})
            if product and report.state == "ordered" and not coming:  # it was ordered, but that order fell through: it runs low again, and whoever orders hears it
                report.sudo().state = "open"
                report.sudo()._tell_buyers()
        else:
            known = reports.sudo().create({
                "name": product.display_name if product else what, "product_id": product.id, "user_ids": [(4, self.env.uid)], "company_id": self.env.company.id,
                "state": "ordered" if coming else "open", **values})
            if not coming:
                known._tell_buyers()
        self._changed()
        return {"told": (self._buyers() - self.env.user).mapped("name"), "coming": coming[:1], "photo_lost": bool(photo) and not picture, "clash": clash}

    @api.model
    def _photo_or_nothing(self, photo):
        """A picture that can't be read must not keep anybody from saying that something is empty.

        Drawings (SVG) can hold programs, and Odoo takes them from admins only. Here everybody sends pictures, so they are left out too."""
        try:
            return photo if photo and ImageProcess(base64.b64decode(photo)).image else False
        except (UserError, ValueError):
            return False
