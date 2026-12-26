import io
import re

from lxml import html
from PIL import Image

from odoo.orm import environments
from odoo.tests import HttpCase, tagged

from .common import BRAND, picture


@tagged("post_install", "-at_install")
class TestPages(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.brand = cls.env["white.label"]._get()
        cls.brand.write({**BRAND, "in_use": False})
        # A website has a name, an icon and languages of its own. They show in the tab of the login page too.
        cls.with_website = "website" in cls.env.registry

    def _switch(self, on, **values):
        self.brand.write({"in_use": on, **values})

    def _page(self, address):
        """The page without the number that's new each time, and what a person reads on it."""
        found = self.url_open(address)
        source = re.sub(r"[0-9a-f]{40}o\d+", "TOKEN", found.text)
        page = html.fromstring(source)
        for unseen in page.xpath("//script | //style | //template"):
            unseen.drop_tree()
        return found.status_code, source, " ".join(page.text_content().split())

    def test_login_page(self):
        _status, before, text = self._page("/web/login")
        self.assertIn("Powered by Odoo", text)
        self._switch(True)
        _status, source, text = self._page("/web/login")
        self.assertIn("Good morning", text)
        self.assertIn("Juniper Lane Nursery, 12 Orchard Road", text)
        self.assertIn("mailto:help@juniperlane.example", source)
        if not self.with_website:
            self.assertIn("<title>Juniper Desk</title>", source)
            self.assertIn("/white_label/favicon.ico?v=", source)
        self.assertNotIn("Odoo", text)
        self.assertNotIn("odoo.com", source)
        self.assertIn('name="password"', source, "the form itself is Odoo's")
        self._switch(False)
        self.assertEqual(self._page("/web/login")[1], before, "switched off, it's the same page as before, to the letter")

    def test_nothing_set_but_the_name(self):
        """A name alone is enough. What isn't given leaves no empty lines or broken pictures."""
        self._switch(True, login_text=False, footer=False, support=False, assistant=False, logo=False, icon=False)
        _status, source, text = self._page("/web/login")
        self.assertIn("Juniper Desk", text)
        self.assertNotIn("Help:", text)
        for unused in ("/white_label/logo", "/white_label/panel", "wl_line"):
            self.assertNotIn(unused, source)

    def test_other_pages(self):
        for address in ("/web/reset_password", "/web/signup", "/no/such/page"):
            status, _source, before = self._page(address)
            if "Odoo" not in before:
                continue  # signing up is off, or the module isn't there that draws this page: then it's the bare message of the web server
            self._switch(True)
            again, source, text = self._page(address)
            self.assertEqual(again, status)
            self.assertNotIn("Odoo", text, address)
            if not self.with_website:
                self.assertIn("<title>Juniper Desk</title>", source)
            self._switch(False)
            self.assertEqual(self._page(address)[2], before)

    def test_without_a_connection(self):
        self._switch(True, icon=picture())
        _status, _source, text = self._page("/odoo/offline")
        self.assertIn("Juniper Desk will load", text)
        self.assertNotIn("Odoo", text)

    def test_a_page_changed_by_people(self):
        self._switch(True)
        view = self.env.ref("web.webclient_offline")
        self.assertIn("Odoo will load", view.arch, "the stored text isn't touched")
        view.arch = view.arch.replace("Odoo will load", "Our Odoo will load")
        self.assertIn("Our Odoo will load", self._page("/odoo/offline")[2])
        # The same for a piece that people add to a page of Odoo
        piece = self.env["ir.ui.view"].create({
            "name": "Ours", "type": "qweb", "inherit_id": self.env.ref("web.login").id, "arch": "<xpath expr='//form' position='after'><p>Odoo, run by us</p></xpath>"})
        self.assertIn("Odoo, run by us", self._page("/web/login")[2])
        piece.arch = "<xpath expr='//form' position='after'><p>Our own Odoo</p></xpath>"
        self.assertIn("Our own Odoo", self._page("/web/login")[2])

    def test_another_language(self):
        self.env["res.lang"]._activate_lang("de_DE")
        self.env["ir.module.module"].search([("name", "in", ["base", "web"])])._update_translations(["de_DE"])
        self._switch(True)
        self.brand.with_context(lang="de_DE").login_text = "Guten Morgen"
        self.opener.headers["Accept-Language"] = "de-DE"
        text = self._page("/odoo/offline")[2]
        self.assertIn("Juniper Desk", text)
        self.assertNotIn("Odoo", text)
        self.assertNotIn("Check your network", text, "it's German")
        if not self.with_website:
            text = self._page("/web/login")[2]
            self.assertIn("Guten Morgen", text)
            self.assertIn("Hilfe: help@juniperlane.example", text)
        source = "Odoo is currently processing another module operation.\nPlease try again later or contact your system administrator."
        text = environments.get_translation("base", "de_DE", source, ())
        self.assertNotIn("Odoo", text)
        self.assertNotIn("currently", text, "it's German")

    def test_phone_app(self):
        before = self.url_open("/web/manifest.webmanifest").json()
        worker = self.url_open("/web/service-worker.js").text
        self._switch(True, icon=picture())
        app = self.url_open("/web/manifest.webmanifest").json()
        self.assertEqual((app["name"], app["short_name"], app["theme_color"]), ("Juniper Desk", "Juniper Desk", "#2f6b4f"))
        self.assertEqual({(icon["sizes"], icon["purpose"]) for icon in app["icons"]}, {("192x192", "any"), ("512x512", "any"), ("192x192", "maskable"), ("512x512", "maskable")})
        for icon in app["icons"]:
            found = self.url_open(icon["src"])
            size = Image.open(io.BytesIO(found.content)).size
            self.assertEqual(("{}x{}".format(*size), found.headers["Content-Type"]), (icon["sizes"], "image/png"))
        self.assertNotEqual(self.url_open("/web/service-worker.js").text, worker, "browsers have to fetch the page for no connection again")
        self._switch(False)
        self.assertEqual(self.url_open("/web/manifest.webmanifest").json(), before)
        self.assertEqual(self.url_open("/web/service-worker.js").text, worker)

    def test_a_long_name_under_the_icon(self):
        self._switch(True, name="The Juniper Lane Garden Center Desk")
        self.assertEqual(self.url_open("/web/manifest.webmanifest").json()["short_name"], "The Juniper")

    def test_pictures(self):
        addresses = ("/white_label/favicon.ico", "/white_label/icon/192", "/white_label/logo", "/white_label/panel")
        self.assertEqual({self.url_open(address).status_code for address in addresses}, {404}, "switched off")
        self._switch(True, logo=picture(size=(300, 100)), icon=picture(), panel_image=picture(size=(800, 600)))
        for address in addresses:
            found = self.url_open(address)
            self.assertEqual(found.status_code, 200)
            self.assertIn("default-src 'none'", found.headers["Content-Security-Policy"])
            self.assertIn("max-age", found.headers["Cache-Control"])
        self.assertEqual(self.url_open("/white_label/icon/9999").status_code, 404, "nobody can make the server draw huge pictures")

    def test_company_logo(self):
        """ "Your logo" of a company that never chose one. A company with a logo keeps it."""
        logo = picture(size=(300, 100))
        self._switch(True, logo=logo)
        company = self.env.ref("base.main_company")
        company.logo = company._get_logo()
        self.assertTrue(company.uses_default_logo)
        self.assertEqual(self.url_open("/web/binary/company_logo").content, self.brand.logo.content)
        company.logo = picture((200, 0, 0, 255), (90, 40))
        self.assertNotEqual(self.url_open("/web/binary/company_logo").content, self.brand.logo.content)

    def test_the_app(self):
        self.authenticate("admin", "admin")
        _status, before, _text = self._page("/odoo")
        self._switch(True)
        _status, source, _text = self._page("/odoo")
        self.assertIn('<meta name="theme-color" content="#2f6b4f"', source)
        self.assertIn("/white_label/icon/180?whole=1", source)
        self.assertIn('"white_label": {"name": "Juniper Desk"', source)
        self._switch(False)
        self.assertNotIn("white_label/icon", self._page("/odoo")[1])
        self.assertNotIn('"white_label"', before)
