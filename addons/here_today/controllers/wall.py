"""The screen on the wall. Whoever has the address sees the names, without a login: so the address ends with a long random key, and there is
nothing else on the page."""
from datetime import UTC

from odoo import fields, http
from odoo.http import request
from odoo.tools import py_to_js_locale


class HereWall(http.Controller):

    def _company(self, key):
        return request.env["res.company"].sudo().search([("here_key", "=", key)], limit=1) if len(key or "") >= 20 else request.env["res.company"].sudo()

    @http.route("/here/<string:key>", type="http", auth="public")
    def page(self, key):
        company = self._company(key)
        if not company:
            raise request.not_found()
        info = {"key": key, "company": company.name, "tz": company._here_zone().key, "lang": py_to_js_locale(company.partner_id.lang or "en_US")}
        response = request.render("here_today.wall", {"info": info})
        response.headers.update({"X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})
        return response

    @http.route("/here/<string:key>/now", type="jsonrpc", auth="public", readonly=True)
    def now(self, key):
        company = self._company(key)
        if not company:
            return {"gone": True}
        now = fields.Datetime.now().replace(tzinfo=UTC)
        return {"now": now.isoformat(), "people": request.env["here.today"].sudo().with_company(company)._wall(company)}
