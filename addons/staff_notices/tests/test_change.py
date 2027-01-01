"""New words: everybody is asked again, and what was confirmed before is kept."""
from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged

from .common import People


@tagged("post_install", "-at_install")
class TestChange(People, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._people()

    def test_change(self):
        notice = self.sent()
        owen, lena = self.line(notice, self.owen_works), self.line(notice, self.lena_works)
        owen.with_user(self.owen).confirm(1)
        notice.action_change()
        notice.write({"name": "The front gate stays locked", "body": "Please use the back gate."})
        self.assertEqual((notice.version_id.name, self.reader.with_user(self.lena).waiting()[0]["title"]), ("The back gate stays locked",) * 2, "Not before it is sent")
        self.assertFalse(self.reader.with_user(self.owen).waiting())
        notice.action_send_change()
        self.assertEqual((notice.asked, notice.done, len(notice.version_ids), notice.changing), (4, 0, 2, False))

        # Owen had confirmed the old words. They stay, and he is asked about the new ones
        waiting = self.reader.with_user(self.owen).waiting()
        self.assertEqual((len(waiting), waiting[0]["title"], waiting[0]["changed"]), (1, "The front gate stays locked", True))
        self.assertEqual((owen.name, bool(owen.read_on), owen.current), ("The back gate stays locked", True, False))
        self.assertEqual((owen.with_user(self.owen).state, waiting[0]["id"]), ("old", self.line(notice, self.owen_works).id), "Nobody takes the old words for what counts")
        new = self.line(notice, self.owen_works)
        self.assertEqual(new.key, owen.key, "The link in his first email leads to the new words")
        self.assertEqual(self.reader._find(owen.key), new)
        self.assertEqual(notice.earlier_ids, owen)
        self.assertEqual(notice.version_ids.filtered(lambda version: version.number == 1).done, 1)

        # Lena had not. She has one line, with the new words
        self.assertEqual((self.line(notice, self.lena_works), lena.name, lena.changed), (lena, "The front gate stays locked", True))
        self.assertEqual(len(notice.sudo().reader_ids), 5)

    def test_away_while_it_changed(self):
        """Owen had confirmed the first words. He was archived when they changed, and now he is back: he is asked about the new ones."""
        notice = self.sent()
        first = self.line(notice, self.owen_works)
        first.with_user(self.owen).confirm(1)
        self.owen_works.active = False
        notice.action_change()
        notice.name = "The front gate stays locked"
        notice.action_send_change()
        self.owen_works.active = True
        self.run_job()
        new = self.line(notice, self.owen_works)
        self.assertEqual((new.name, new.changed, bool(new.read_on), notice.missing), ("The front gate stays locked", True, False, 4))
        self.assertEqual((first.current, bool(first.read_on), self.reader._find(first.key)), (False, True, new), "What he had confirmed stays, and his old link leads to the new words")
        self.run_job()
        self.assertEqual(len(notice.sudo().reader_ids.filtered(lambda line: line.employee_id == self.owen_works)), 2)

    def test_nobody_confirms_words_they_have_not_seen(self):
        notice = self.sent()
        line = self.line(notice, self.lena_works)
        notice.action_change()
        notice.body = "Something else"
        notice.action_send_change()
        self.assertEqual(line.with_user(self.lena).confirm(1), "changed", "Lena still had the old words on her screen")
        self.assertFalse(line.read_on)
        self.assertEqual(line.with_user(self.lena).with_context(seen=1).action_confirm()["params"]["type"], "warning")
        self.assertEqual(line.with_user(self.lena).with_context(seen=2).action_confirm()["params"]["type"], "success")
        self.assertTrue(line.read_on)

    def test_leave_it(self):
        notice = self.sent()
        notice.action_change()
        with self.assertRaisesRegex(UserError, "Nothing is different"):
            notice.action_send_change()
        notice.name = "?"
        notice.action_keep()
        self.assertEqual((notice.name, notice.changing, len(notice.version_ids)), ("The back gate stays locked", False, 1))
        with self.assertRaises(UserError):
            notice.name = "?"
        self.assertFalse(notice.action_send_change(), "A second click on Send the change")

    def test_change_what_nobody_has_seen(self):
        start = fields.Datetime.add(fields.Datetime.now(), days=1)
        notice = self.write_notice(start=start, until=fields.Datetime.add(start, days=1))
        notice.action_send()
        notice.action_change()
        notice.name = "The front gate stays locked"
        notice.action_send_change()
        self.run_job(fields.Datetime.add(start, minutes=1))
        lines = notice.sudo().reader_ids
        self.assertEqual((len(lines), set(lines.mapped("name")), any(lines.mapped("changed"))), (4, {"The front gate stays locked"}, False))

    def test_old_words_stay_as_they_were(self):
        """Not even a manager writes in what people have confirmed, and neither in who has."""
        notice = self.sent()
        version, line = notice.version_id, self.line(notice, self.owen_works).with_user(self.dana)
        for call in (lambda: version.write({"name": "?"}), version.unlink, lambda: version.create({"notice_id": notice.id, "number": 9, "name": "?"}), line.unlink,
                     lambda: line.write({"read_on": fields.Datetime.now()}), lambda: line.create({"notice_id": notice.id, "version_id": version.id, "employee_id": self.dana_works.id})):
            with self.assertRaises(AccessError):
                call()

    def test_two_languages(self):
        self.env["res.lang"]._activate_lang("es_MX")
        self.owen.lang = "es_MX"
        notice = self.write_notice()
        notice.update_field_translations("name", {"es_MX": "La puerta de atrás está cerrada"})
        notice.action_send()
        self.assertEqual(self.reader.with_user(self.owen).with_context(lang="es_MX").waiting()[0]["title"], "La puerta de atrás está cerrada")
        self.assertEqual(self.reader.with_user(self.lena).with_context(lang="en_US").waiting()[0]["title"], "The back gate stays locked")
        self.run_job()
        mails = {message.reader_id.employee_id: message.mail_id.subject for message in self.out(notice, "email")}
        self.assertEqual((mails[self.owen_works], mails[self.lena_works]), ("La puerta de atrás está cerrada", "The back gate stays locked"))
        notice.action_change()
        with self.assertRaises(UserError):
            notice.action_send_change()
        notice.update_field_translations("name", {"es_MX": "La puerta de atrás está abierta"})  # only one language is different
        notice.action_send_change()
        self.assertEqual(len(notice.version_ids), 2)
