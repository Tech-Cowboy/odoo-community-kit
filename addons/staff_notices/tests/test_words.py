"""Letters, pictures and PDFs."""
import io

from PIL import Image

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged
from odoo.tools.binary import BinaryBytes

from odoo.addons.staff_notices.models.words import count, pieces, plain

from .common import People

PDF = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF"


def photo(width=3000, height=2000, turned=False):
    """A photo as a phone makes it, with the place where it was taken."""
    image, exif, out = Image.new("RGB", (width, height), "#2f7d4f"), Image.Exif(), io.BytesIO()
    exif.get_ifd(0x8825)[1] = "N"
    exif[0x010F] = "Made-up phone"
    if turned:
        exif[0x0112] = 6
    image.save(out, "JPEG", exif=exif)
    return BinaryBytes(out.getvalue(), filename="gate.jpg")


@tagged("post_install", "-at_install")
class TestWords(People, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._people()

    def test_letters(self):
        self.assertEqual(plain("“Gate” – it’s locked… \U0001F331  mañana está cerrado ☀️"), '"Gate" - it\'s locked... mañana esta cerrado')
        self.assertEqual([count(words) for words in ("a" * 160, "a" * 161, "a" * 306, "a" * 307, "ж" * 70, "ж" * 71)], [1, 2, 2, 3, 1, 2])
        self.assertEqual(plain("Ворота"), "Ворота")

    def test_pieces(self):
        self.assertEqual(pieces("See https://juniperlane.example/map. Thanks"), [
            {"text": "See ", "url": False}, {"text": "https://juniperlane.example/map", "url": "https://juniperlane.example/map"}, {"text": ". Thanks", "url": False}])
        self.assertEqual([piece["url"] for piece in pieces("javascript:alert(1) <a href='x'>data:text/html,x</a>")], [False])
        self.assertEqual(pieces(False), [])

    def test_picture(self):
        """Smaller, the right way up, and without the place where it was taken."""
        notice = self.write_notice(picture=photo(turned=True))
        image = Image.open(io.BytesIO(notice.picture.content))
        self.assertEqual((image.format, image.size), ("JPEG", (1067, 1600)))
        self.assertFalse(dict(image.getexif()))
        self.assertNotIn(b"Made-up phone", notice.picture.content)
        small = self.write_notice(picture=photo(300, 200))
        self.assertNotIn(b"Made-up phone", small.picture.content, "Also a small one")
        notice.action_send()
        self.assertEqual(notice.version_id.picture.content, notice.picture.content)
        out = io.BytesIO()
        Image.new("RGBA", (40, 40), (0, 0, 0, 0)).save(out, "PNG")
        notice = self.write_notice(picture=BinaryBytes(out.getvalue()))
        self.assertEqual(Image.open(io.BytesIO(notice.picture.content)).getpixel((5, 5)), (255, 255, 255), "What is see-through is white, not black")
        for bad in (b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", b"not a picture"):
            with self.assertRaises(UserError):
                self.write_notice(picture=BinaryBytes(bad))

    def test_photo_does_not_wear_out(self):
        """JPEG loses something each time it is drawn. So that happens once, and not with every copy of the words."""
        out = io.BytesIO()
        Image.effect_noise((900, 600), 80).convert("RGB").save(out, "JPEG", quality=70)
        notice = self.write_notice(picture=BinaryBytes(out.getvalue()))
        drawn = notice.picture.content
        self.assertNotEqual(drawn, out.getvalue())
        notice.action_send()
        self.assertEqual(notice.version_id.picture.content, drawn)
        notice.action_change()
        with self.assertRaisesRegex(UserError, "Nothing is different"):
            notice.action_send_change()
        notice.body = "Something else"
        notice.action_send_change()
        self.assertEqual((notice.version_id.number, notice.version_id.picture.content), (2, drawn))
        notice.action_change()
        notice.action_keep()
        self.assertEqual(notice.picture.content, drawn)
        # Nobody gets around it by saying that theirs is a copy
        mine = self.env["staff.notice"].with_user(self.dana).with_context(notice_copy=True).create({"name": "?", "picture": photo(300, 200)})
        self.assertNotIn(b"Made-up phone", mine.picture.content)

    def test_pdf(self):
        self.write_notice(file=BinaryBytes(PDF, filename="map.pdf"))
        for bad in (b"<html><script>alert(1)</script></html>", b"just words"):
            with self.assertRaisesRegex(UserError, "Only a PDF"):
                self.write_notice(file=BinaryBytes(bad, filename="map.pdf"))

    def test_nobody_puts_another_file_in_its_place(self):
        """Not even past the notice, through Odoo's list of all files."""
        notice = self.write_notice(file=BinaryBytes(PDF, filename="map.pdf"))
        notice.action_send()
        self.env.flush_all()
        stored = self.env["ir.attachment"].sudo().search([("res_model", "in", ("staff.notice", "staff.notice.version")), ("res_field", "=", "file"), ("res_id", "in", (notice.id, notice.version_id.id))])
        self.assertEqual(len(stored), 2)
        for user in (self.dana, self.owen):
            for one in stored:
                for call in (lambda one: one.write({"raw": BinaryBytes(b"%PDF-1.4 other")}), lambda one: one.unlink()):
                    with self.assertRaises(AccessError):
                        call(one.with_user(user))
            other = self.env["ir.attachment"].with_user(user).create({"name": "other.pdf", "raw": BinaryBytes(b"%PDF-1.4 other")})
            with self.assertRaises(AccessError), self.env.cr.savepoint():
                other.write({"res_model": "staff.notice.version", "res_field": "file", "res_id": notice.version_id.id})
        with self.assertRaises(AccessError):
            stored[0].with_user(self.owen).read(["raw"])
        self.assertEqual(self.reader.with_user(self.owen).search([]).file.content, PDF, "Owen reads it on his own line")
