from odoo.tests import new_test_user, tagged

from odoo.addons.mail.tests.common import MailCommon

from .common import BRAND, picture


@tagged("post_install", "-at_install")
class TestMails(MailCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.brand = cls.env["white.label"]._get()
        cls.brand.write({**BRAND, "logo": picture(size=(300, 100))})
        cls.clara = cls.env["res.partner"].create({"name": "Clara Odoo", "email": "clara@harborcafe.example"})

    def _written(self, act):
        with self.mock_mail_gateway():
            act()
        self.assertTrue(self._mails, "nothing was sent")
        return "".join(str(mail["body"]) for mail in self._mails)

    def test_a_message_to_a_customer(self):
        def send():
            self.clara.with_user(self.user_employee).message_post(
                body="Do you use Odoo too? Our purple is #875A7B.", partner_ids=self.clara.ids, message_type="comment", subtype_xmlid="mail.mt_comment", email_layout_xmlid=frame)

        for frame in ("mail.mail_notification_layout", "mail.mail_notification_light"):
            self.brand.in_use = False
            before = self._written(send)
            self.assertNotIn("Juniper Lane Nursery, 12 Orchard Road", before)
            self.brand.in_use = True
            mail = self._written(send)
            self.assertIn("/white_label/logo?v=", mail)
            self.assertIn("Juniper Lane Nursery, 12 Orchard Road", mail)
            self.assertIn("mailto:help@juniperlane.example", mail)
            self.assertNotIn("Powered by", mail)
            self.assertIn("Do you use Odoo too? Our purple is #875A7B.", mail, "what a person wrote")
            self.assertNotIn("#875a7b", mail.replace("Our purple is #875A7B", "").lower())

    def test_each_company_keeps_its_own_logo(self):
        """The customers of one company don't know the other. One without a logo of its own, and a database with one company, have that of the brand."""
        def send():
            self.clara.with_user(self.user_employee).message_post(
                body="Hello", partner_ids=self.clara.ids, message_type="comment", subtype_xmlid="mail.mt_comment", email_layout_xmlid=frame)

        company = self.user_employee.company_id
        self.env["res.company"].create({"name": "Fern Hollow"})
        for frame in ("mail.mail_notification_layout", "mail.mail_notification_light"):
            for logo, shown, not_shown in ((picture(size=(200, 80)), f"/logo.png?company={company.id}", "/white_label/logo"), (False, "/white_label/logo", "/logo.png?company=")):
                company.logo = logo
                mail = self._written(send)
                self.assertIn(shown, mail)
                self.assertNotIn(not_shown, mail)

    def test_invitation(self):
        """Odoo's own template for a new user: "... invites you to connect to Odoo", with links to odoo.com below it."""
        if "signup_type" not in self.env["res.partner"]._fields:
            self.skipTest("auth_signup isn't installed")
        theo = new_test_user(self.env, "theo", groups="base.group_user", email="theo@juniperlane.example", name="Theo Banks")
        self.brand.in_use = False
        self.assertIn("Odoo", self._written(theo.action_reset_password))
        self.brand.in_use = True
        for context in ({}, {"create_user": True}):
            mail = self._written(theo.with_context(**context).action_reset_password)
            self.assertIn("Juniper Desk", mail)
            self.assertNotIn("Odoo", mail)
            self.assertNotIn("odoo.com", mail)
            self.assertNotIn("#875a7b", mail.lower())

    def test_a_drawing_as_the_logo(self):
        """Most mail programs don't show SVG. The name stands there instead."""
        drawing = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10"/></svg>'
        self.brand.write({"in_use": True, "logo": type(self.brand.logo)(drawing) if self.brand.logo else drawing})
        mail = self._written(lambda: self.clara.message_post(body="Hello", partner_ids=self.clara.ids, subtype_xmlid="mail.mt_comment"))
        self.assertNotIn("/white_label/logo", mail)
        self.assertIn("Juniper Desk", mail)
