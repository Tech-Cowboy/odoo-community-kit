"""Where the code on a label leads."""
from odoo import http
from odoo.http import request


class Label(http.Controller):
    @http.route("/fix/<int:thing>", type="http", auth="user")
    def fix(self, thing):
        """Opens the page to report something, with this machine filled in. Whoever is not logged in does that first and lands here again.

        The address is short, so that the code has few and large squares, and it is ours: a printed label keeps working when the page moves."""
        return request.redirect(f"/odoo/easy-repairs/{thing}")
