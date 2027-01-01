"""The small page behind the button in an email or a text. It needs no login: the long key in its address is the permission, for one notice and
one person. There is nothing else to see here, and it is gone when the notice is over.

Opening it confirms nothing. Mail programs open links by themselves, to look for something bad. Only the button does it, and a button
sends a form, which no such program does."""
from urllib.parse import quote

from odoo import http
from odoo.http import request

OPEN = {"type": "http", "auth": "public", "website": False, "sitemap": False, "save_session": False}
CLOSED = {
    "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex, nofollow", "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
}


class NoticePage(http.Controller):

    def _reader(self, key):
        """The line behind this key, in the language of the person it belongs to."""
        reader = request.env["staff.notice.reader"].sudo()._find(key)
        return reader.with_context(lang=reader._lang_of(reader.employee_id)) if reader else reader

    def _answer(self, template, values, lang="en_US", status=200):
        page = request.env["ir.qweb"].sudo().with_context(lang=lang)._render(template, {**values, "html_lang": lang.replace("_", "-")})
        return request.make_response(f"<!DOCTYPE html>\n{page}", list(CLOSED.items()), status=status)

    def _over(self):
        """The same answer for a wrong key and for a notice that is over, so that nobody can find out which keys exist."""
        return self._answer("staff_notices.over", {}, status=404)

    @http.route("/notice/<string:key>", methods=["GET"], readonly=True, **OPEN)
    def notice(self, key, said=None, **_kw):
        if not (reader := self._reader(key)):
            return self._over()
        return self._answer("staff_notices.page", {**reader._page_values(), "key": key, "said": said}, reader.env.lang)

    @http.route("/notice/<string:key>/confirm", methods=["POST"], csrf=False, **OPEN)
    def confirm(self, key, seen="", **_kw):
        """No csrf token: it would protect a login, and there is none. Whoever doesn't have the key can't send this form."""
        if request.httprequest.method != "POST":
            return self._over()  # Odoo answers OPTIONS for every route; only a real POST, from the button, may confirm
        if not (reader := self._reader(key)):
            return self._over()
        # isdecimal, not isdigit: "²" passes isdigit but int() would throw. A capped length keeps a page of digits from reaching int().
        which = int(seen) if seen.isdecimal() and len(seen) < 10 else 0
        said = reader._confirm(which, "link")
        return request.redirect(f"/notice/{quote(key)}" + ("?said=changed" if said == "changed" else ""))

    @http.route("/notice/<string:key>/stop", methods=["POST"], csrf=False, **OPEN)
    def stop(self, key, **_kw):
        """No more texts, for people who have no login to say so."""
        if request.httprequest.method != "POST":
            return self._over()
        if not (reader := self._reader(key)):
            return self._over()
        reader.employee_id._no_more_texts()
        return request.redirect(f"/notice/{quote(key)}?said=stopped")

    @http.route(["/notice/<string:key>/<any(picture,file):what>"], methods=["GET"], readonly=True, **OPEN)
    def file(self, key, what, **_kw):
        reader = self._reader(key)
        if not reader or not reader[what]:
            return self._over()
        kind, name = ("image/jpeg", "picture.jpg") if what == "picture" else ("application/pdf", "notice.pdf")
        # Browsers show a PDF inside a page of their own, and the strict policy of the small page could stop that
        headers = {**CLOSED, "Content-Security-Policy": "frame-ancestors 'none'", "Content-Type": kind, "Content-Disposition": f"inline; filename={name}", "X-Content-Type-Options": "nosniff"}
        return request.make_response(reader[what].content, list(headers.items()))
