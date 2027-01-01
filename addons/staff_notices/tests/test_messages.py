"""Emails and texts: once, to whom they are meant, in the right hours, and never without a yes."""
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger

from .common import NIGHT, NOON, People, utc


@tagged("post_install", "-at_install")
class TestMessages(People, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._people()

    # ---- email -------------------------------------------------------------------------------------------------------------------------
    def test_email(self):
        notice = self.sent(body="Please use the <b>front</b> gate.\n\nThe way:\nhttps://juniperlane.example/map.")
        self.run_job()
        messages = self.out(notice, "email")
        self.assertEqual(len(messages), 3, "Caleb has no address")
        mail = messages.filtered(lambda one: one.reader_id.employee_id == self.theo_works).mail_id
        key = self.line(notice, self.theo_works).key
        self.assertEqual((mail.subject, mail.email_to), ("The back gate stays locked", '"Theo Banks" <theo@juniperlane.example>'))
        self.assertIn("office@juniperlane.example", mail.email_from)
        self.assertIn("dana@juniperlane.example", mail.reply_to, "An answer goes to whoever wrote the notice")
        self.assertIn(f"/notice/{key}", mail.body_html)
        self.assertIn("&lt;b&gt;front&lt;/b&gt;", mail.body_html, "What somebody pastes in stays text")
        self.assertRegex(mail.body_html, r'gate\.<br/?><br/?>The way:<br/?><a [^>]*href="https://juniperlane\.example/map"', "Outlook only knows real line breaks")
        self.assertEqual(sum(self.line(notice, person).key in mail.body_html for person in (self.owen_works, self.lena_works, self.theo_works)), 1)
        self.run_job()
        self.assertEqual(len(self.out(notice, "email")), 3)

    def test_nobody_gets_it_twice(self):
        """The database itself refuses a second line, whatever happens in the program."""
        notice = self.sent()
        self.env["staff.notice.message"]._put
        with self.assertRaises(Exception), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            self.env["staff.notice.message"]._put(self.line(notice, self.theo_works))

    def test_who_has_read_it_gets_no_email(self):
        notice = self.sent()
        self.line(notice, self.owen_works).with_user(self.owen).confirm(1)
        self.run_job()
        self.assertEqual(sorted(self.out(notice, "email").mapped("state")), ["dropped", "sent", "sent"])
        self.assertEqual(self.env["mail.mail"].search_count([("email_to", "like", "owen@")]), 0)

    def test_only_in_odoo(self):
        notice = self.sent(by_email=False)
        self.run_job()
        self.assertFalse(self.out(notice, "email") + self.out(notice, "text"))

    def test_an_email_that_did_not_get_out(self):
        notice = self.sent()
        self.run_job()
        line = self.line(notice, self.theo_works)
        self.assertEqual((line.told_how, line.trouble), ("Email", ""))
        line.message_ids.mail_id.write({"state": "exception", "failure_reason": "No such address"})
        line.invalidate_recordset()
        self.assertIn("No such address", line.trouble)
        self.assertEqual(self.line(notice, self.caleb_works).trouble, "Nothing reaches them. Tell them yourself.")

    @mute_logger("odoo.addons.staff_notices.models.message")
    def test_one_that_fails_does_not_stop_the_others(self):
        notice, original = self.sent(), type(self.env["staff.notice.message"])._send_email

        def send(message, reader):
            if reader.employee_id == self.owen_works:
                raise ValueError("Something nobody thought of")
            return original(message, reader)

        with patch.object(self.registry["staff.notice.message"], "_send_email", send):
            self.run_job()
        self.assertEqual({one.reader_id.employee_id: one.state for one in self.out(notice, "email")}, {self.owen_works: "failed", self.lena_works: "sent", self.theo_works: "sent"})

    def test_remind_and_change_have_their_own_subject(self):
        notice = self.sent()
        self.run_job()
        notice.sudo().reader_ids.told_on = fields.Datetime.now() - timedelta(hours=5)
        notice.action_remind()
        self.run_job()
        notice.action_change()
        notice.name = "The front gate stays locked"
        notice.action_send_change()
        self.run_job()
        mails = self.env["mail.mail"].search([("email_to", "like", "theo@")], order="id")
        self.assertEqual(mails.mapped("subject"), ["The back gate stays locked", "Reminder: The back gate stays locked", "Changed: The front gate stays locked"])

    # ---- texts -------------------------------------------------------------------------------------------------------------------------
    def test_no_texts_unless_somebody_wants_them(self):
        """Three things have to be true: the company has switched them on, the notice says so, and the person has said yes."""
        self.say_yes(self.owen_works)
        self.theo_works.mobile_phone = "(512) 555-0124"  # only a number in the file
        off = self.sent_at(NOON, by_text=True)
        self.company.notice_texts = "on"
        without = self.sent_at(NOON)
        with_text = self.sent_at(NOON, by_text=True)
        self.run_job(NOON)
        self.assertFalse(self.out(off, "text") + self.out(without, "text"))
        message = self.out(with_text, "text")
        self.assertEqual((message.reader_id.employee_id, message.state, message.sms_id.number), (self.owen_works, "sent", "+15125550121"))
        self.assertEqual(message.sms_id.body, f"Juniper Lane Nursery: The back gate stays locked. Read and confirm: {message.reader_id._link()}")
        self.assertNotIn("front gate", message.sms_id.body, "A text shows on a locked phone, so only the title is in it")

    def test_practice(self):
        self.say_yes(self.owen_works)
        self.company.notice_texts = "practice"
        notice = self.sent_at(NOON, by_text=True)
        self.run_job(NOON)
        self.assertEqual((self.out(notice, "text").state, self.env["sms.sms"].search_count([("number", "=", "+15125550121")])), ("practice", 0))

    def test_how_many_texts(self):
        self.company.notice_texts = "on"
        self.say_yes(self.owen_works, self.theo_works)
        notice = self.write_notice(by_text=True, name="The gate is locked")
        self.assertEqual((notice.text_people, notice.texts), (2, 2))
        notice.name = "The gate is locked because the new lock came today and only two of us have a key, and please don't climb over the fence, which is not as strong as it looks"
        self.assertEqual((notice.text_people, notice.texts), (2, 4), "Too long for one text each")
        notice.name = "Ворота закрыты до воскресенья"
        self.assertEqual(notice.texts, 4, "Other alphabets take more room")

    def test_no_text_at_night(self):
        """The company is on UTC, as every new one is. It counts what the clock says where the person is."""
        self.assertIn(self.company.tz, (False, "UTC"))
        self.company.notice_texts = "on"
        self.say_yes(self.owen_works)
        notice = self.sent_at(NIGHT, by_text=True)
        self.run_job(NIGHT)
        message, morning = self.out(notice, "text"), utc(2026, 12, 23, 14, 0)
        self.assertEqual((message.state, message.at, len(message.sms_id)), ("waiting", morning, 0), "8 in the morning in Chicago")
        self.assertTrue(self.env["ir.cron.trigger"].search([("cron_id", "=", self.env.ref("staff_notices.cron_notices").id), ("call_at", "=", morning)]))
        line = self.line(notice, self.owen_works)
        with patch.object(fields.Datetime, "now", staticmethod(lambda: NIGHT)):
            line.invalidate_recordset()
            self.assertIn("text on Wed, Dec 23, 8:00", line.with_user(self.dana).told_how.replace("\u202f", " "))
        self.run_job(morning - timedelta(minutes=1))
        self.assertEqual(message.state, "waiting")
        self.run_job(morning + timedelta(minutes=1))
        self.assertEqual(message.state, "sent")

    def test_read_before_the_morning(self):
        self.company.notice_texts = "on"
        self.say_yes(self.owen_works, self.theo_works)
        notice = self.sent_at(NIGHT, by_text=True)
        self.run_job(NIGHT)
        with patch.object(fields.Datetime, "now", staticmethod(lambda: NIGHT)):
            self.line(notice, self.owen_works).with_user(self.owen).confirm(1)
        self.theo_works._no_more_texts()
        self.run_job(utc(2026, 12, 23, 15, 0))
        self.assertEqual(self.out(notice, "text").mapped("state"), ["dropped", "dropped"])
        self.assertFalse(self.env["sms.sms"].search([("number", "like", "+1512555012")]))

    def test_the_hours_when_the_clocks_change(self):
        """8 o'clock on the wall is an hour earlier or later for the computer after those two nights."""
        reach, zone = self.env["staff.notice.reach"], self.env["staff.notice.reach"]._zone(self.owen_works, self.company)
        for now, morning in ((utc(2026, 3, 8, 4, 0), utc(2026, 3, 8, 13, 0)), (utc(2026, 3, 7, 4, 0), utc(2026, 3, 7, 14, 0)), (utc(2026, 11, 1, 4, 0), utc(2026, 11, 1, 14, 0)), (utc(2026, 10, 31, 4, 0), utc(2026, 10, 31, 13, 0))):
            self.assertEqual(reach._daytime(now, self.company, zone), morning)
        self.company.write({"notice_text_from": 0, "notice_text_to": 24})
        self.assertEqual(reach._daytime(utc(2026, 3, 8, 8, 30), self.company, zone), utc(2026, 3, 8, 8, 30))

    def test_the_list_of_who_wants_no_texts(self):
        self.company.notice_texts = "on"
        self.say_yes(self.owen_works)
        self.env["phone.blacklist"].create({"number": "+15125550121"})
        notice = self.sent_at(NOON, by_text=True)
        self.run_job(NOON)
        self.assertEqual((self.out(notice, "text").state, len(self.out(notice, "text").sms_id)), ("dropped", 0))

    def test_a_text_that_did_not_get_out(self):
        self.company.notice_texts = "on"
        self.say_yes(self.owen_works)
        notice = self.sent_at(NOON, by_text=True)
        self.run_job(NOON)
        sms = self.out(notice, "text").sms_id
        sms.action_set_error("sms_credit")
        sms.unlink()  # Odoo clears it away after a while
        line = self.line(notice, self.owen_works)
        line.invalidate_recordset()
        self.assertIn("Insufficient Credit", line.trouble)

    def test_copy_of_the_database(self):
        """In a copy for trying things out, nobody gets a text."""
        self.company.notice_texts = "on"
        self.env.flush_all()
        with self.env.registry.cursor() as _cursor, open(__file__.replace("tests/test_messages.py", "data/neutralize.sql"), encoding="utf-8") as script:
            self.env.cr.execute(script.read())
        self.env.invalidate_all()
        self.assertEqual(self.company.notice_texts, "practice")

    def test_reminder_costs(self):
        """Before a reminder, the page says how many texts it will be, and only for those who are missing."""
        self.company.notice_texts = "on"
        self.say_yes(self.owen_works, self.theo_works)
        notice = self.sent(by_text=True)
        self.assertEqual(notice.texts, 2)
        self.line(notice, self.owen_works).with_user(self.owen).confirm(1)
        notice.invalidate_recordset()
        self.assertEqual(notice.texts, 1)
        with self.assertRaises(UserError):
            notice.action_remind()
