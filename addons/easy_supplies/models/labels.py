"""The label for the shelf, with a code that opens this supply on a phone."""
import io

import qrcode

from odoo import api, models
from odoo.tools.image import image_data_uri


class ProductProduct(models.Model):
    _inherit = "product.product"

    def _label_address(self):
        """The address in the code: the one people reach this system at, from the settings."""
        self.ensure_one()
        return f"{self.get_base_url()}/supply/{self.id}"

    def _label_code(self):
        """The code as a picture inside the page, so that printing doesn't have to fetch anything. It has sharp edges, which phones read best."""
        code = qrcode.QRCode(error_correction=qrcode.ERROR_CORRECT_M, box_size=12, border=0)
        code.add_data(self._label_address())
        picture = io.BytesIO()
        code.make_image().save(picture)
        return image_data_uri(picture.getvalue())

    def _label_place(self):
        shelf = self._shelf()
        return shelf._supply_name() if shelf else ""

    @api.model
    def _label_sheets(self, products):
        """Ten labels to a sheet, two next to each other.

        Odoo only checks the first of the products in the address of a report. If that one may be read, it prints the others, whoever they belong to."""
        products.check_access("read")
        supplies = list(products.filtered("is_supply"))
        rows = [supplies[at:at + 2] for at in range(0, len(supplies), 2)]
        return [rows[at:at + 5] for at in range(0, len(rows), 5)]


class ProductTemplate(models.Model):
    _inherit = "product.template"

    def supplies_print_labels(self):
        """The button above the list. Every size or color has a label of its own."""
        self.check_access("read")
        return self.env.ref("easy_supplies.labels").report_action(self.product_variant_ids.filtered("is_supply").ids)
