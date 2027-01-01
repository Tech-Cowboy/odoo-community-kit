"""The page behind a label for people without a login: drivers, helpers, customers. Only while the switch in the settings is on.

The long key in the address is the permission, for this one machine. It shows its name, its place and its picture, and takes a report. What
others have reported stays inside: here it only says that somebody did."""
import base64
from urllib.parse import quote

from odoo import SUPERUSER_ID, http
from odoo.http import request
from odoo.tools import consteq

OPEN = {"type": "http", "auth": "public", "website": False, "sitemap": False, "save_session": False}
LARGEST = 15 * 1024 * 1024  # bytes of a photo. Phones send a tenth of that after our page has made it smaller
SAFE = {
    "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex, nofollow", "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; img-src 'self' data:; style-src 'self'; script-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
}


class Guest(http.Controller):
    def _thing(self, thing, key):
        """The machine of this label, if the switch is on and the key is right."""
        found = request.env["maintenance.equipment"].with_user(SUPERUSER_ID).search([("id", "=", thing)])
        return found if found and found._guests_may() and found.label_key and key.isascii() and consteq(found.label_key, key) else found.browse()

    def _page(self, found, key, status=200, **values):
        page = request.env["ir.qweb"].sudo()._render("easy_repairs.guest", {
            "thing": found, "company": found.company_id or request.env.company, "address": f"/fix/{found.id}/{quote(key)}", "text": "", "who": "", "said": "", "urgent": False, **values})
        return request.make_response(f"<!DOCTYPE html>\n{page}", list(SAFE.items()), status=status)

    @http.route("/fix/<int:thing>/<string:key>", methods=["GET"], **OPEN)
    def show(self, thing, key, said="", **_kw):
        """Whoever has a login gets the usual page, and so does everybody while the switch is off: then the login comes first."""
        found = self._thing(thing, key)
        if not found or request.env.user._is_internal():
            return request.redirect(f"/fix/{thing}")
        return self._page(found, key, said=said)

    @http.route("/fix/<int:thing>/<string:key>/send", methods=["POST"], csrf=False, **OPEN)
    def send(self, thing, key, text="", who="", urgent="", photo=None, **_kw):
        """No csrf token: it would protect a login, and there is none. Whoever doesn't have the key can't send this form."""
        if request.httprequest.method != "POST" or not (found := self._thing(thing, key)):
            return request.redirect(f"/fix/{thing}")
        if not text.strip():
            return self._page(found, key, said="empty", who=who, urgent=urgent)
        picture = photo.read(LARGEST + 1) if hasattr(photo, "read") else b""
        said = found._guest_report(text, who, bool(urgent), base64.b64encode(picture).decode() if 0 < len(picture) <= LARGEST else False, bool(picture))
        if said == "many":
            return self._page(found, key, said=said, text=text, who=who, urgent=urgent)
        return request.redirect(f"/fix/{thing}/{quote(key)}?said={said}", code=303)

    @http.route("/fix/<int:thing>/<string:key>/photo", methods=["GET"], **OPEN)
    def photo(self, thing, key, **_kw):
        found = self._thing(thing, key)
        if not found.photo_small:
            raise request.not_found()
        return request.make_response(found.photo_small.content, [("Content-Type", found.photo_small.mimetype), *SAFE.items()])
