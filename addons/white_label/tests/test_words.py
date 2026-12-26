from odoo.tests import TransactionCase, tagged
from odoo.tools.translate import LazyTranslate, _

from ..models.words import rename, rename_html, rename_view
from .common import BRAND

_lt = LazyTranslate(__name__)
LAZY = _lt("Odoo is resting.")


@tagged("post_install", "-at_install")
class TestWords(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.brand = cls.env["white.label"]._get()
        cls.brand.write(BRAND)
        cls.names = cls.env["white.label"]._current()

    def test_the_program_gets_your_name(self):
        for text, expected in (
            ("Odoo helps you track all activities", "Juniper Desk helps you track all activities"),
            ("Welcome to Odoo", "Welcome to Juniper Desk"),
            ("Odoo's Discuss application", "Juniper Desk's Discuss application"),
            ("Handle by Emails or in Odoo.", "Handle by Emails or in Juniper Desk."),
            ("OdooBot has a request", "Juniper has a request"),
            ("Try typing @OdooBot", "Try typing @Juniper"),
        ):
            self.assertEqual(rename(text, self.names), expected)

    def test_the_maker_keeps_theirs(self):
        for text in (
            "Copyright © 2004 Odoo S.A.", "Odoo SA", "Odoo", " Odoo ", "Get it with Odoo Enterprise", "Odoo Community Edition", "Odoo Proprietary License v1.0",
            "https://www.odoo.com/Odoo", "Sign in with Odoo.com", "x.Odoo", "write to help@Odoo", "Runs on Odoo 20", "Please contact Odoo support", "odoo", "Odoos",
        ):
            self.assertEqual(rename(text, self.names), text)

    def test_only_texts_of_a_screen(self):
        source = """<form string="Odoo form"><field name="x" help="In Odoo" context="{'Odoo': 1}" placeholder="{{ 'Odoo rocks' }}"/>
            <a href="/Odoo here">More in Odoo</a><script>Odoo runs</script><t t-out="'In Odoo'"/><attribute name="class">Odoo look</attribute>
            <attribute name="help">Ask Odoo</attribute>Tail of Odoo</form>"""
        found = rename_view(source, self.names)
        for kept in ("{'Odoo': 1}", "{{ 'Odoo rocks' }}", "/Odoo here", "<script>Odoo runs", "'In Odoo'", ">Odoo look<"):
            self.assertIn(kept, found)
        for renamed in ('string="Juniper Desk form"', 'help="In Juniper Desk"', "More in Juniper Desk", "Ask Juniper Desk", "Tail of Juniper Desk"):
            self.assertIn(renamed, found)

    def test_the_example_in_an_empty_field(self):
        view = self.env["res.partner"].get_view(self.env.ref("base.view_partner_form").id)["arch"]
        self.assertIn('placeholder="e.g. https://www.example.com"', view)
        self.assertNotIn("https://www.odoo.com", view)

    def test_signatures_go(self):
        link = '<a href="https://www.odoo.com?utm_source=db">'
        for source, expected in (
            (f"<p>Powered by {link}Odoo</a></p>", "<p></p>"),
            (f"<p>Powered by {link}<span>Odoo</span></a>. <b>Next</b></p>", "<p><b>Next</b></p>"),
            (f"<div>{link}Powered by <span>Odoo</span></a></div>", "<div></div>"),
            (f'<div><b>Total</b>Powered by {link}<img src="/web/static/img/logo.png" alt="Odoo Logo"/></a></div>', "<div><b>Total</b></div>"),
            (f"<p><b>Juniper Lane</b> uses {link}Odoo</a>\nto run its business.</p>", "<p><b>Juniper Lane</b> uses Juniper Desk\nto run its business.</p>"),
        ):
            self.assertEqual(rename_html(source, self.names), expected)
        manual = f"<p>Read {link}the manual of Odoo about invoices</a>.</p>"
        self.assertEqual(rename_html(manual, self.names), manual.replace("of Odoo", "of Juniper Desk"), "a link with a purpose stays")

    def test_texts_in_code(self):
        self.assertEqual(_("Odoo is resting."), "Juniper Desk is resting.")
        self.assertEqual(self.env._("Odoo is resting."), "Juniper Desk is resting.")
        self.assertEqual(str(LAZY), "Juniper Desk is resting.")
        self.assertEqual(self.env._("%s wrote to Odoo", "Odoo Fans"), "Odoo Fans wrote to Juniper Desk", "a customer keeps the name")
        self.brand.write({"name": "100% Green & Co"})
        self.assertEqual(self.env._("%s wrote to Odoo", "Clara"), "Clara wrote to 100% Green & Co")
        self.assertEqual(self.env._("Odoo is resting."), "100% Green & Co is resting.")
        self.brand.write({"in_use": False})
        self.assertEqual(self.env._("Odoo is resting."), "Odoo is resting.")

    def test_what_people_wrote_stays(self):
        text = "We use Odoo too. Is Odoo easy?"
        partner = self.env["res.partner"].create({"name": "Odoo Fans", "comment": text, "email": "fans@odoofans.example"})
        message = partner.message_post(body=text)
        self.assertEqual(partner.web_read({"name": {}, "comment": {}}), [{"id": partner.id, "name": "Odoo Fans", "comment": f"<p>{text}</p>"}])
        self.assertIn(text, message.body)
        view = self.env["ir.ui.view"].create({"name": "mine", "model": "res.partner", "type": "form", "arch": '<form><p>My own Odoo help</p></form>'})
        self.assertIn("My own Odoo help", self.env["res.partner"].get_view(view.id)["arch"])
        template = self.env["mail.template"].create({"name": "mine", "model_id": self.env["ir.model"]._get("res.partner").id, "subject": "About Odoo", "body_html": f"<p>{text}</p>"})
        self.assertEqual(template._render_field("subject", partner.ids)[partner.id], "About Odoo")
        self.assertIn(text, template._render_field("body_html", partner.ids)[partner.id])
