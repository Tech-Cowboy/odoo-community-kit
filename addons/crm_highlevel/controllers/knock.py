"""An address that a workflow in GoHighLevel can call when something changes, so that Odoo looks right away.

It takes nothing from the call but that it is time to look. What changed, Odoo asks GoHighLevel itself, with its own key. So whoever finds
this address can make Odoo look, and nothing else. It ends with a long secret, and an administrator can make a new one at any time."""
import hmac

from odoo import http
from odoo.http import request


class Knock(http.Controller):
    @http.route("/highlevel/look/<string:secret>", type="http", auth="public", methods=["POST"], csrf=False, save_session=False, website=False)
    def look(self, secret, **_whatever):
        account = request.env["highlevel.account"].sudo()._the_one()
        if not account.secret or not hmac.compare_digest(account.secret.encode(), secret.encode()):
            return request.make_response("Not found", status=404)
        if account.state == "on":
            account._knock()  # at most one look in 30 seconds, so that nobody can use up the calls that GoHighLevel allows
        return request.make_response("Thank you", headers=[("Content-Type", "text/plain"), ("X-Robots-Tag", "noindex")])
