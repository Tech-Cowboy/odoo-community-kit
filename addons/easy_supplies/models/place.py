"""Places are Odoo's own storage locations. Nothing is renamed: our page only leaves out the "WH/Stock/" in front."""
from odoo import api, fields, models
from odoo.exceptions import UserError


class StockLocation(models.Model):
    _inherit = "stock.location"

    is_supply_place = fields.Boolean("Made for Supplies", readonly=True, help="Added on the Setup page of Supplies, and can be changed there.")

    @api.model
    def default_get(self, fields):
        values = super().default_get(fields)
        if self.env.context.get("default_is_supply_place"):
            self.env["easy.supplies"]._needs_warehouse()
            values["location_id"] = self._main_place(self.env.company).id  # a new shelf stands in the stock room, not anywhere
        return values

    @api.model
    def _main_place(self, company):
        return self.env["stock.warehouse"].sudo().search([("company_id", "=", company.id)], limit=1).lot_stock_id

    def _supply_name(self):
        """What people say: "Potting shed", or "Potting shed, Shelf 2". Odoo writes WH/Stock/Potting shed/Shelf 2."""
        self.ensure_one()
        names, place = [], self
        main = self.warehouse_id.lot_stock_id
        while place and place != main and place.usage == "internal":
            names.insert(0, place.name)
            place = place.location_id
        if self.env["stock.warehouse"].search_count([("company_id", "=", self.company_id.id)], limit=2) > 1:
            names.insert(0, self.warehouse_id.name or "")
        return ", ".join(name for name in names if name) or self.name

    @api.depends_context("supply_places")
    def _compute_display_name(self):
        super()._compute_display_name()
        if self.env.context.get("supply_places"):
            for place in self.filtered("name"):
                place.display_name = place.sudo()._supply_name()

    def _get_putaway_strategy(self, product, quantity=0, package=None, packaging=None, additional_qty=None):
        """Supplies go to their own shelf, also when somebody takes them in on Odoo's pages. A rule that was made in Inventory comes first."""
        place = super()._get_putaway_strategy(product, quantity=quantity, package=package, packaging=packaging, additional_qty=additional_qty)
        if place == self and len(product) == 1 and product.is_supply:
            shelf = product.with_company(self.company_id or self.env.company)._shelf()
            if shelf and shelf._child_of(self):
                return shelf.sudo(self.env.su)
        return place


class EasySupplies(models.AbstractModel):
    _inherit = "easy.supplies"

    @api.model
    def _has_warehouse(self):
        return bool(self.env["stock.location"]._main_place(self.env.company))

    @api.model
    def _needs_warehouse(self):
        """Odoo makes a warehouse for the first company only. In every other one somebody has to add it, and until then there is no shelf and no
        door for what comes in. Odoo itself would only say that a required field is missing."""
        if not self._has_warehouse():
            raise UserError(self.env._(
                "%s has no warehouse yet, so there is no place to count or to take things in. Whoever looks after Inventory can add one there, "
                "under Configuration > Warehouses.", self.env.company.name))
