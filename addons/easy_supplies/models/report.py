"""Somebody says at the shelf that something runs low, and what became of it."""
from odoo import api, fields, models

WAITING = ("open", "ordered")


class EasySupplyReport(models.Model):
    _name = "easy.supply.report"
    _description = "A Supply Runs Low"
    _inherit = ["mail.thread"]
    _order = "id desc"

    name = fields.Char("What", required=True, readonly=True)
    product_id = fields.Many2one(
        "product.product", "Supply", readonly=True, ondelete="cascade", index=True, help="Empty for something that is not on the list yet.")
    left = fields.Char("How Many Were Left", readonly=True)
    note = fields.Char("Note", readonly=True)
    photo_ids = fields.One2many("easy.supply.photo", "report_id", "Photos", readonly=True)
    user_ids = fields.Many2many("res.users", string="Reported By", readonly=True, help="Everybody who said so hears what became of it.")
    state = fields.Selection(
        [("open", "Not ordered yet"), ("ordered", "Ordered"), ("closed", "Closed")], default="open", required=True, readonly=True, index=True)
    outcome = fields.Char("What Became of It", readonly=True)
    company_id = fields.Many2one("res.company", "Company", required=True, readonly=True, default=lambda self: self.env.company, index=True)

    # Two people at the same shelf in the same minute are one report.
    _one_at_a_time = models.UniqueIndex("(product_id, company_id) WHERE state != 'closed' AND product_id IS NOT NULL")

    @api.model
    def _waiting(self, products=None):
        """Reports nobody has settled yet, about these products or about anything."""
        about = [("product_id", "in", products.ids)] if products is not None else []
        return self.sudo().search([("state", "in", WAITING), ("company_id", "=", self.env.company.id), *about])

    def _for_page(self):
        self.ensure_one()
        photos = self.photo_ids.filtered(lambda photo: photo.user_id == self.env.user or self.env["easy.supplies"]._may_order())
        return {
            "id": self.id, "name": self.name, "product": self.product_id.id, "left": self.left or "", "note": self.note or "",
            "photos": [{"id": photo.id, "who": photo.user_id.name} for photo in photos],
            "who": self.user_ids.mapped("name"), "state": self.state, "outcome": self.outcome or "",
            "when": fields.Datetime.to_string(self.create_date),
        }

    @api.model
    def _now_on_the_list(self, report, product):
        """Somebody asked for it, and now it is a supply. From here on the request belongs to it: whoever asked hears when it is ordered and here."""
        if self.env["easy.supplies"]._may_order():
            self._waiting().filtered(lambda one: one.id == report and not one.product_id).write({"product_id": product.id, "name": product.display_name})

    # ---- what becomes of it --------------------------------------------------------------------------------------------------------------------

    @api.model
    def _ordered(self, lines):
        """An order was placed, on our page or in Purchase. Whoever said that it runs low hears when it should be here."""
        supplies = self.env["easy.supplies"]
        for report in self._waiting(lines.product_id).filtered(lambda report: report.state == "open"):
            line = lines.filtered(lambda line: line.product_id == report.product_id)[:1]
            quantity = supplies._amount(line.product_uom_qty, line.product_id.uom_id.name)
            day = supplies._day_of(line.date_planned)
            report.state = "ordered"
            report._settle(self.env._("Ordered"), self.env._("%(amount)s, should be here on %(day)s.", amount=quantity, day=report._day_in_words(day)))

    @api.model
    def _came(self, moves):
        """Something came in, on our page or on Odoo's."""
        supplies = self.env["easy.supplies"]
        for report in self._waiting(moves.product_id):
            mine = moves.filtered(lambda move: move.product_id == report.product_id)
            amount = supplies._amount(sum(mine.mapped("quantity_product_uom")), report.product_id.uom_id.name)
            places = ", ".join(place._supply_name() for place in mine.move_line_ids.location_dest_id)
            report.state = "closed"
            report._settle(self.env._("It's here"), self.env._("%(amount)s came: %(place)s.", amount=amount, place=places))

    @api.model
    def _not_coming(self, products):
        """The order was cancelled. If nothing else is on its way, it runs low as before, and whoever orders sees it on the list again."""
        coming = self.env["easy.supplies"]._coming(products)[0]
        for report in self._waiting(products).filtered(lambda report: report.state == "ordered" and not coming[report.product_id.id]):
            report.state = "open"
            report._settle(self.env._("Not coming after all"), self.env._("It is on the list to be ordered again."))

    def _settle(self, title, text):
        self.ensure_one()
        self.outcome = f"{title}: {text}" if text else title
        self._tell(self.user_ids, title, text)


class EasySupplyPhoto(models.Model):
    """Each photo belongs to the person who took it. Several people can say the same about a supply, and that is one report, but what one of them
    photographed is only for whoever orders."""
    _name = "easy.supply.photo"
    _description = "A Photo of a Supply"
    _rec_name = "user_id"

    report_id = fields.Many2one("easy.supply.report", required=True, readonly=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="report_id.company_id")
    user_id = fields.Many2one("res.users", "Sent By", required=True, readonly=True, ondelete="cascade")
    photo = fields.Image("Photo", max_width=1600, max_height=1600, required=True, readonly=True)
