from odoo import models


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    def session_info(self):
        # The browser has to know before it draws the first screen, so the answer travels with the page itself.
        info = super().session_info()
        info["tidy_screens"] = self.env.user.tidy_screens
        return info
