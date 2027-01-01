"""The page for the day, without a login. Whoever has the link sees it, so it holds nothing that isn't meant for everybody (see `_for_everybody`)."""

import hashlib
from functools import cache

from odoo import http
from odoo.http import request
from odoo.tools import file_open

HEADERS = [
    ("Cache-Control", "no-store"),
    ("X-Robots-Tag", "noindex, nofollow"),
    ("Referrer-Policy", "no-referrer"),
    ("X-Content-Type-Options", "nosniff"),
    ("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
                                "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"),
]


@cache
def _version():
    """Browsers keep these two files for days. With another ending after an update they fetch them again."""
    digest = hashlib.sha256()
    for name in ("day.css", "day.js"):
        with file_open(f"event_plan/static/day/{name}", "rb") as file:
            digest.update(file.read())
    return digest.hexdigest()[:10]


class EventDay(http.Controller):

    @http.route("/event-day/<string:key>", type="http", auth="public", methods=["GET"], sitemap=False, save_session=False)
    def page(self, key):
        event = request.env["event.plan.link"].sudo()._find_event(key)
        if not event:
            return self._answer("event_plan.day_gone", {}, status=404)
        return self._answer("event_plan.day_page", {"day": request.env["event.plan"]._for_everybody(event), "key": key})

    @http.route("/event-day/<string:key>/now", type="http", auth="public", methods=["GET"], sitemap=False, save_session=False)
    def now(self, key):
        """The same once more, for a page that is already open: it asks again and again (see `look` in day.js)."""
        event = request.env["event.plan.link"].sudo()._find_event(key)
        if not event:
            return request.make_json_response({"gone": True}, headers=HEADERS, status=404)
        return request.make_json_response(request.env["event.plan"]._for_everybody(event), headers=HEADERS)

    @http.route("/event-day/code/<int:event_id>", type="http", auth="user", methods=["GET"], sitemap=False)
    def code(self, event_id):
        """The sheet with the QR code, for the wall in the break room."""
        event = request.env["event.plan"]._event(event_id)
        link = request.env["event.plan.link"].search([("event_id", "=", event.id)], limit=1)
        if not link:
            raise request.not_found()
        return self._answer("event_plan.day_code", {
            "day": request.env["event.plan"]._for_everybody(event), "picture": link._picture(), "url": link._url(), "known": link._address()[1]})

    def _answer(self, template, values, status=200):
        response = request.render(template, dict(values, version=_version(), lang=(request.env.lang or "en_US").replace("_", "-")), status=status)
        response.headers.extend(HEADERS)
        return response
