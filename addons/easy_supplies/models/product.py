"""What makes a product a supply: one tick, the place where it is kept, and what people know about it by heart.

Everything else is Odoo's own: the unit, the category, the photo, the stores and their prices."""
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class ProductTemplate(models.Model):
    _inherit = "product.template"

    is_supply = fields.Boolean("Supply", help="Something you use up yourselves. It shows up on the Supplies page.")
    supply_place_id = fields.Many2one(
        "stock.location", "Kept At", company_dependent=True, domain="[('usage', '=', 'internal'), ('company_id', '=', allowed_company_ids[0])]",
        help="The shelf or room where it is kept. What comes in is put there.")
    supply_low_at = fields.Float(
        "Running Low At", company_dependent=True, digits="Product Unit",
        help="Say that it runs low when this many are left. Leave it at 0, and the page works it out from how long one lasts.")
    supply_days = fields.Float(
        "One Lasts About", company_dependent=True, digits=(16, 1),
        help="In days. A first guess, only used until people have counted a few times.")

    @api.model_create_multi
    def create(self, vals_list):
        """On the page, whoever orders can put on the list what somebody asked for. The page says in the context which request that was."""
        products = super().create(vals_list)
        asked = self.env.context.get("supply_asked_for")
        if asked and len(products) == 1 and products.is_supply:
            self.env["easy.supply.report"]._now_on_the_list(asked, products.product_variant_id)
        return products

    @api.onchange("is_supply")
    def _onchange_is_supply(self):
        if self.is_supply:  # without this, Odoo doesn't keep track of how many there are
            self.is_storable = True

    @api.constrains("is_supply", "type", "is_storable", "tracking")
    def _check_is_supply(self):
        for product in self:
            if product.is_supply and (product.type != "consu" or not product.is_storable or product.tracking):
                raise ValidationError(self.env._(
                    "“%s” can't be a supply: Odoo has to keep track of how many there are (“Track Inventory”), without lots or serial numbers.",
                    product.name))

    @api.constrains("supply_place_id")
    def _check_supply_place(self):
        """Everybody may count, and a count goes to this place. So it can't be one of another company, or one that isn't a shelf at all."""
        for product in self.filtered("supply_place_id"):
            if not product._shelf():
                raise ValidationError(self.env._(
                    "“%(place)s” is not a place where %(company)s keeps things.",
                    place=product.sudo().supply_place_id.display_name, company=self.env.company.name))

    def _shelf(self):
        """Where this company keeps it, or nothing. The rest of the package asks here, so that a place which was closed since then, or which
        belongs to somebody else, never gets a count or a delivery."""
        company = self.env.company
        return self.with_company(company).sudo().supply_place_id.filtered(
            lambda place: place.active and place.usage == "internal" and place.company_id == company)


class ProductProduct(models.Model):
    _inherit = "product.product"

    # The day on which whoever orders was told that it runs low. Empty again as soon as there is enough.
    supply_told_on = fields.Date("Told That It Runs Low", company_dependent=True, readonly=True, copy=False)

    def _shelf(self):
        return self.product_tmpl_id._shelf()

    def write(self, vals):
        """See ProductSupplierinfo.write: the same for a size or color that is moved to another product."""
        done = super().write(vals)
        if "product_tmpl_id" in vals:
            self.check_access("write")
        return done


class ProductSupplierinfo(models.Model):
    _inherit = "product.supplierinfo"

    def write(self, vals):
        """Odoo asks before a change whether somebody may change this price, and not again afterwards. So whoever may only change the prices of
        supplies could make one of them the price of something that is sold. Here it is asked again, about the product it belongs to now."""
        done = super().write(vals)
        if "product_tmpl_id" in vals or "product_id" in vals:
            self.check_access("write")
        return done
