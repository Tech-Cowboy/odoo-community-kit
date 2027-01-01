"""The small page behind the link, as a phone sees it. No login, one key, one notice."""
from datetime import timedelta

from odoo import fields
from odoo.tests import HttpCase, tagged
from odoo.tools.binary import BinaryBytes

from .common import YES, People
from .test_words import PDF, photo


@tagged("post_install", "-at_install")
class TestPage(People, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._people()

    def page(self, notice, employee=None):
        return f"/notice/{self.line(notice, employee or self.theo_works).key}"

    def test_opening_it_confirms_nothing(self):
        """Some mail programs open every link by themselves."""
        notice = self.sent(body="Please use the <script>alert(1)</script> gate.")
        address, line = self.page(notice), self.line(notice, self.theo_works)
        for _again in range(3):
            answer = self.url_open(address)
        self.assertEqual(answer.status_code, 200)
        for words in ("The back gate stays locked", "Juniper Lane Nursery", "Theo Banks", "Dana Whitlock", "I've read this", "&lt;script&gt;alert(1)&lt;/script&gt;"):
            self.assertIn(words, answer.text)
        self.assertNotIn("<script", answer.text)
        self.assertNotIn("Lena", answer.text)
        self.url_open(f"{address}/confirm")  # the address of the button, opened like a link
        self.url_open(address, method="HEAD")
        line.invalidate_recordset()
        self.assertFalse(line.read_on)
        for name, value in (("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"), ("X-Frame-Options", "DENY")):
            self.assertEqual(answer.headers[name], value)
        self.assertIn("noindex", answer.headers["X-Robots-Tag"])
        self.assertIn("frame-ancestors 'none'", answer.headers["Content-Security-Policy"])
        self.assertNotIn("Set-Cookie", answer.headers)

    def test_options_does_nothing(self):
        """Odoo lets OPTIONS through to every page, also to those that only take the button. It must neither confirm nor take back a yes to texts."""
        notice = self.sent()
        self.theo_works.sudo().write({**YES, "notice_yes_by_id": self.dana.id})
        self.env.flush_all()
        address, line = self.page(notice), self.line(notice, self.theo_works)
        self.url_open(f"{address}/confirm?seen=1", method="OPTIONS")
        self.url_open(f"{address}/stop", method="OPTIONS")
        line.invalidate_recordset()
        self.theo_works.invalidate_recordset()
        self.assertFalse(line.read_on)
        self.assertTrue(self.theo_works.notice_yes_on)

    def test_a_strange_seen_is_not_a_crash(self):
        """A clever or broken value in the form must not turn into a 500 with a traceback in the log."""
        notice = self.sent()
        address = self.page(notice)
        for odd in ("\N{SUPERSCRIPT TWO}", "9" * 5000, "NaN"):
            answer = self.url_open(f"{address}/confirm", data={"seen": odd})
            self.assertNotEqual(answer.status_code, 500, f"seen={odd[:8]!r} did not crash")

    def test_the_button(self):
        notice = self.sent()
        address, line = self.page(notice), self.line(notice, self.theo_works)
        answer = self.url_open(f"{address}/confirm", data={"seen": "1"})
        self.assertEqual((answer.status_code, answer.url.partition("/notice/")[2]), (200, line.key))
        self.assertIn("You have confirmed this", answer.text)
        self.assertNotIn("<button", answer.text)
        line.invalidate_recordset()
        first = line.read_on
        self.assertEqual((bool(first), line.read_how), (True, "link"))
        self.url_open(f"{address}/confirm", data={"seen": "1"})
        line.invalidate_recordset()
        self.assertEqual(line.read_on, first)
        self.assertEqual(notice.done, 1)

    def test_changed_while_reading(self):
        notice = self.sent()
        address = self.page(notice)
        notice.action_change()
        notice.name = "The front gate stays locked"
        notice.action_send_change()
        for seen in ("1", "", "x", "-1"):
            answer = self.url_open(f"{address}/confirm", data={"seen": seen})
            self.assertIn("This is the new wording", answer.text)
        self.assertIn("The front gate stays locked", answer.text)
        self.assertFalse(self.line(notice, self.theo_works).read_on)
        self.assertIn("You have confirmed this", self.url_open(f"{address}/confirm", data={"seen": "2"}).text)

    def test_wrong_and_old_keys(self):
        """One answer for all of them, so that nobody learns which keys exist."""
        notice = self.sent(picture=photo(400, 300), file=BinaryBytes(PDF))
        gone, over = self.sent(), self.sent()
        addresses = ["/notice/x", f"/notice/{'x' * 22}", "/notice/%00", self.page(over)]
        over.sudo().write({"start": fields.Datetime.now() - timedelta(days=3), "until": fields.Datetime.now() - timedelta(minutes=1)})
        addresses.append(self.page(gone))
        self.line(gone, self.theo_works).with_user(self.dana).action_new_link()
        key = self.line(notice, self.caleb_works).key
        self.caleb_works.active = False
        addresses.append(f"/notice/{key}")
        self.env.flush_all()
        for address in addresses:
            for path, method in (("", "GET"), ("/confirm", "POST"), ("/stop", "POST"), ("/picture", "GET"), ("/file", "GET")):
                with self.subTest(address + path):
                    answer = self.url_open(address + path, data={"seen": "1"} if method == "POST" else None, method=method)
                    self.assertEqual(answer.status_code, 404)
                    self.assertIn("This notice is over", answer.text)
                    self.assertNotIn("back gate", answer.text)
        self.assertFalse(self.env["staff.notice.reader"].search_count([("read_on", "!=", False), ("notice_id.company_id", "=", self.company.id)]))

    def test_picture_and_pdf(self):
        notice = self.sent(picture=photo(400, 300), file=BinaryBytes(PDF))
        bare = self.sent(name="Without")
        address = self.page(notice)
        text = self.url_open(address).text
        self.assertIn(f"{address}/picture", text)
        self.assertIn(f"{address}/file", text)
        picture, file = self.url_open(f"{address}/picture"), self.url_open(f"{address}/file")
        self.assertEqual((picture.headers["Content-Type"], picture.content), ("image/jpeg", notice.version_id.picture.content))
        self.assertEqual((file.headers["Content-Type"], file.content), ("application/pdf", PDF))
        self.assertNotIn("default-src", file.headers["Content-Security-Policy"], "The browser shows a PDF with a page of its own")
        self.assertEqual(self.url_open(f"{self.page(bare)}/picture").status_code, 404)
        self.assertEqual(self.url_open(f"{address}/key").status_code, 404)

    def test_no_more_texts(self):
        notice = self.sent()
        address = self.page(notice)
        self.assertNotIn("No more texts", self.url_open(address).text)
        self.theo_works.sudo().write(YES)
        self.env.flush_all()
        self.assertIn("No more texts to my phone", self.url_open(address).text)
        self.url_open(f"{address}/stop")  # only opened
        self.theo_works.invalidate_recordset()
        self.assertTrue(self.theo_works.notice_number)
        self.assertIn("No more texts.", self.url_open(f"{address}/stop", method="POST").text)
        self.theo_works.invalidate_recordset()
        self.assertFalse(self.theo_works.notice_number or self.theo_works.notice_yes_on)

    def test_language(self):
        self.env["res.lang"]._activate_lang("es_MX")
        self.theo_works.lang = "es_MX"
        notice = self.write_notice()
        notice.update_field_translations("body", {"es_MX": "Usen la puerta de enfrente."})
        notice.action_send()
        answer = self.url_open(self.page(notice))
        self.assertIn("Usen la puerta de enfrente.", answer.text)
        self.assertIn('lang="es-MX"', answer.text)

    def test_files_over_the_web(self):
        """The addresses of Odoo itself look at who is asking."""
        notice = self.sent(picture=photo(400, 300), file=BinaryBytes(PDF))
        mine, theirs = self.line(notice, self.owen_works), self.line(notice, self.lena_works)
        self.authenticate("owen@juniperlane.example", "owen@juniperlane.example")
        self.assertEqual(self.url_open(f"/web/content/staff.notice.reader/{mine.id}/file").content, PDF)
        self.assertEqual(self.url_open(f"/web/image/staff.notice.reader/{mine.id}/picture").content, notice.version_id.picture.content)
        for address in (f"/web/content/staff.notice.reader/{theirs.id}/file", f"/web/content/staff.notice/{notice.id}/file", f"/web/content/staff.notice.version/{notice.version_id.id}/file"):
            self.assertNotEqual(self.url_open(address).content, PDF, address)
