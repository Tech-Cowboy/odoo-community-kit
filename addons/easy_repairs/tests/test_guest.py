"""Somebody without a login scans the label: what they see, what they can send, and what stays closed to them."""
import base64
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import HttpCase, tagged
from odoo.tools import html2plaintext

from .common import Nursery


@tagged("post_install", "-at_install")
class TestGuest(Nursery, HttpCase):
    def setUp(self):
        super().setUp()
        self.env["ir.config_parameter"].set_str("web.base.url", self.base_url())
        self.switch()

    def switch(self, on=True):
        self.env["res.config.settings"].create({"easy_guests": on}).execute()
        self.pump.invalidate_recordset()
        self.address = self.pump._label_address().removeprefix(self.base_url())

    def send(self, text="Water drips", photo=None, address=None, **values):
        files = {"photo": ("photo.jpg", photo)} if photo is not None else None
        answer = self.url_open(f"{address or self.address}/send", data={"text": text, **values}, files=files, allow_redirects=False)
        self.env.invalidate_all()
        return answer

    def reports(self):
        return self.env["maintenance.request"].search([("equipment_id", "=", self.pump.id)], order="id")

    def test_the_way_of_a_report(self):
        page = self.url_open(self.address)
        self.assertEqual(page.status_code, 200)
        self.assertIn("Irrigation pump", page.text)
        self.assertIn("Greenhouse 2", page.text)
        self.assertNotIn("has reported something", page.text)
        answer = self.send("Water drips\r\nSince this morning", photo=base64.b64decode(self.photo()), who="  Sam  Hill ")
        self.assertEqual((answer.status_code, answer.headers["Location"]), (303, f"{self.address}?said=thanks"))
        report = self.reports()
        self.assertEqual((report.name, report.guest, report.reporter_id.id, report.maintenance_team_id, report.priority), ("Water drips", "Sam Hill", False, self.team, "0"))
        self.assertIn("Since this morning", html2plaintext(report.description))
        self.assertTrue(report.photo)
        self.assertEqual(self.heard(self.owen), ["To repair: Water drips"])
        self.assertIn("Reported by Sam Hill, without a login", self.env["mail.notification"].search([("res_partner_id", "=", self.owen.partner_id.id)]).mail_message_id.body)
        self.assertEqual(self.env["maintenance.request"].with_user(self.owen).easy_board()["cards"][0]["reporter"], "Sam Hill, without a login")
        page = self.url_open(f"{self.address}?said=thanks").text
        self.assertIn("It is on its way", page)
        self.assertIn("has reported something", self.url_open(self.address).text)
        report.with_user(self.owen).easy_done()
        self.assertNotIn("has reported something", self.url_open(self.address).text)

    def test_what_they_dont_see(self):
        """Somebody reports in Odoo with names in it. Outside, it only says that there is a report."""
        self.report(text="Lena left the valve open again")
        page = self.url_open(self.address).text
        self.assertIn("has reported something", page)
        for secret in ("Lena", "valve", "Owen", "Repairs"):
            self.assertNotIn(secret, page)

    def test_off_and_wrong_keys(self):
        """Then it's the usual label: whoever scans it is asked for a login, and nobody learns which machines there are."""
        other = self.env["maintenance.equipment"].create({"name": "Cooler", "technician_user_id": False})
        self.assertTrue(other.label_key and other.label_key != self.pump.label_key)
        key = self.address.rsplit("/", 1)[1]
        wrong = [f"/fix/{self.pump.id}/{other.label_key}", f"/fix/{other.id}/{key}", f"/fix/999999/{key}", f"/fix/{self.pump.id}/x", f"/fix/{self.pump.id}/%C3%A4"]
        addresses = [self.address, *wrong]
        for off in (False, True):
            if off:
                self.switch(False)
                self.assertEqual(self.pump._label_address(), f"{self.base_url()}/fix/{self.pump.id}")
                addresses = [self.base_url().join(["", address]).removeprefix(self.base_url()) for address in [f"/fix/{self.pump.id}/{key}", *wrong]]
            for address in addresses if off else wrong:
                with self.subTest(address=address, off=off):
                    for answer in (self.url_open(address, allow_redirects=False), self.send(address=address)):
                        self.assertEqual(answer.status_code, 303)
                        self.assertRegex(answer.headers["Location"], r"/fix/\d+$")
                    self.assertEqual(self.url_open(f"{address}/photo").status_code, 404)
        self.assertFalse(self.reports())

    def test_a_new_code_closes_the_old_one(self):
        old = self.address
        with self.assertRaises(AccessError):
            self.pump.with_user(self.lena).easy_new_label()
        with self.assertRaises(AccessError):
            self.pump.with_user(self.owen).read(["label_key"])
        self.pump.with_user(self.dana).easy_new_label()
        self.assertEqual(self.send(address=old).headers["Location"], f"/fix/{self.pump.id}")
        self.assertNotEqual(self.pump._label_address(), self.base_url() + old)
        self.pump.active = False
        self.assertFalse(self.reports())

    def test_who_has_a_login_gets_the_usual_page(self):
        self.authenticate(self.lena.login, self.lena.login)
        self.assertEqual(self.url_open(self.address, allow_redirects=False).headers["Location"], f"/fix/{self.pump.id}")

    def test_what_can_go_wrong(self):
        self.assertIn("Please write in a few words", self.send("  \r\n ", who="Sam").text)
        self.assertEqual(self.send("It smokes", photo=b"this is no picture").headers["Location"], f"{self.address}?said=nophoto")
        self.assertFalse(self.reports().photo)
        self.assertEqual(self.reports().guest, "Somebody")
        self.send("It smokes", urgent="1")  # the answer got lost, and now it can't wait
        self.assertEqual(self.reports().mapped("priority"), ["3"])
        self.send("A very long first line " * 20)
        long = self.reports()[-1]
        self.assertLess(len(long.name), 100)
        self.assertIn("A very long first line " * 19, html2plaintext(long.description).replace("\n", " "))
        self.send("<script>alert(1)</script>\r\n<b>bold</b>")
        self.assertNotIn("<script", self.reports()[-1].description)
        self.assertIn("&lt;b&gt;", self.reports()[-1].description)

    def test_not_a_hundred_of_them(self):
        for number in range(6):
            self.assertIn("said=thanks", self.send(f"Report {number}").headers["Location"])
        answer = self.send("One too many", who="Sam")
        self.assertIn("a lot of reports", answer.text)
        self.assertIn("One too many", answer.text, "What was typed isn't lost")
        self.assertEqual(len(self.reports()), 6)
        self.report(text="Lena has a login")
        self.env.cr.execute("UPDATE maintenance_request SET create_date = %s WHERE guest IS NOT NULL", [fields.Datetime.now() - timedelta(hours=2)])
        self.env.invalidate_all()
        self.assertIn("said=thanks", self.send("Two hours later").headers["Location"])

    def test_nobody_else_may_write_a_guest(self):
        report = self.report()
        with self.assertRaises(AccessError):
            report.with_user(self.dana).guest = "Somebody else"
