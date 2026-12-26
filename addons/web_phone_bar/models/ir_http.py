from odoo import models


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    def session_info(self):
        """The bar is there with the page, without another question to the server. People change between their companies in the browser,
        so it gets the places of each."""
        info = super().session_info()
        if self.env.user._is_internal():
            info["phone_bar"] = {company.id: company._phone_bar_places() for company in self.env.user.company_ids}
        return info
