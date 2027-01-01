"""Where the code on a label leads."""
from odoo import http
from odoo.http import request


class Label(http.Controller):
    @http.route("/supply/<int:supply>", type="http", auth="user")
    def supply(self, supply):
        """Opens the page with this supply. Whoever is not logged in does that first and lands here again.

        The address is short, so that the code has few and large squares, and it is ours: a printed label keeps working when the page moves."""
        return request.redirect(f"/odoo/supplies/{supply}")
