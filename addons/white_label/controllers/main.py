"""The pictures of the brand, open to everybody: the login page and emails show them before anybody has logged in. And the app on a phone."""
from odoo import api, http
from odoo.http import request
from odoo.tools import BinaryBytes

from odoo.addons.web.controllers.binary import Binary
from odoo.addons.web.controllers.webmanifest import WebManifest

from ..models import pictures

MONTH = 3600 * 24 * 30  # browsers may keep these pictures: the addresses carry ?v=, a new number with each change


class Pictures(http.Controller):

    def _brand(self):
        brand = request.env["white.label"].sudo().search([("in_use", "=", True)], limit=1)
        if not brand:
            raise request.not_found()
        return brand

    def _send(self, data, kind, keep=MONTH):
        # Drawings can contain scripts: nothing in them may run when somebody opens the address
        safe = "default-src 'none'; style-src 'unsafe-inline'"
        return request.make_response(data, [("Content-Type", kind), ("Content-Security-Policy", safe), ("Cache-Control", f"public, max-age={keep}")])

    @http.route("/white_label/favicon.ico", type="http", auth="public", readonly=True)
    def favicon(self, **query):
        brand = self._brand()
        return self._send(pictures.favicon(brand.icon.content, brand.name, brand.main_color), "image/x-icon")

    @http.route("/white_label/icon/<int:size>", type="http", auth="public", readonly=True)
    def icon(self, size, whole=False, **query):
        if size not in pictures.SIZES:
            raise request.not_found()
        brand = self._brand()
        return self._send(pictures.icon(brand.icon.content, brand.name, brand.main_color, size, whole=bool(whole)), "image/png")

    @http.route("/white_label/logo", type="http", auth="public", readonly=True)
    def logo(self, **query):
        return self._picture("logo")

    @http.route("/white_label/panel", type="http", auth="public", readonly=True)
    def panel(self, **query):
        return self._picture("panel_image")

    def _picture(self, name, **options):
        picture = self._brand()[name]
        if not picture:
            raise request.not_found()
        return self._send(picture.content, picture.mimetype, **options)


class CompanyLogo(Binary):

    @http.route()
    def company_logo(self, dbname=None, **kw):
        """Pages for customers and some emails show the logo of the company. Where none was ever chosen, that's a picture that says "Your logo"."""
        env = request.db and request.env(user=request.session.uid or api.SUPERUSER_ID, su=True)
        brand = env and env["white.label"]._current()
        if brand and brand["has_logo"]:
            number = str(kw.get("company") or "")
            company = env["res.company"].browse(int(number)).exists() if number.isdigit() else env.user.company_id
            if company.uses_default_logo:
                return Pictures()._picture("logo", keep=60)
        return super().company_logo(dbname=dbname, **kw)


class PhoneApp(WebManifest):

    def _get_webmanifest(self):
        manifest = super()._get_webmanifest()
        brand = request.env["white.label"]._current()
        if brand:
            name, version, bar = brand["name"], brand["version"], brand["colors"]["bar"]
            manifest.update({
                "name": name, "short_name": short(name), "theme_color": bar, "background_color": "#ffffff",
                "icons": [{
                    "src": f"/white_label/icon/{size}?v={version}{'&whole=1' if use == 'maskable' else ''}", "sizes": f"{size}x{size}", "type": "image/png", "purpose": use,
                } for use in ("any", "maskable") for size in (192, 512)],
            })
        return manifest

    def _get_service_worker_content(self):
        """The helper that shows a page without a connection keeps that page. A changed last line makes browsers fetch it again."""
        brand = request.env["white.label"]._current()
        return super()._get_service_worker_content() + (f"\n// {brand['version']}\n" if brand else "")

    @http.route()
    def offline(self):
        response = super().offline()
        brand = request.env["white.label"]._current()
        if brand:
            record = request.env["white.label"].sudo()._get()
            response.qcontext["odoo_icon"] = BinaryBytes(pictures.icon(record.icon.content, record.name, record.main_color, 192))
        return response


def short(name):
    """What fits under an icon: whole words, up to twelve letters."""
    words, line = name.split(), ""
    for word in words:
        if len(f"{line} {word}".strip()) > 12:
            break
        line = f"{line} {word}".strip()
    return line or name[:12]
