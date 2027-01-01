"""Who was really told, and by what. A manager relies on this list, so it must not say more than it knows. Also: where a link went, and whose yes it is."""
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.addons.base.tests.common import MockSmtplibCase
from odoo.addons.sms.tools.sms_api import SmsApi
from odoo.addons.staff_notices import uninstall_hook
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger

from .common import NIGHT, NOON, People, utc

HERS = "+15125550199"  # a number of Dana's own


@tagged("post_install", "-at_install")
class TestTold(People, MockSmtplibCase, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._people()

    def told(self, notice, person):
        line = self.line(notice, person)
        line.invalidate_recordset()
        return line.told_how, line.trouble

    def send_mails(self, notice, broken=()):
        """Odoo sends them for real, only the mail server is a stand-in."""
        with self.mock_smtplib_connection():
            take = type(self.testing_smtp_session).send_message

            def send_message(session, message, smtp_from, smtp_to_list):
                if set(smtp_to_list) & set(broken):
                    raise OSError("Mailbox is full")
                take(session, message, smtp_from, smtp_to_list)

            type(self.testing_smtp_session).send_message = send_message
            self.out(notice, "email").mail_id.send()

    def send_texts(self, notice, state):
        """The same for texts: what the service of Odoo answers."""
        def answer(_api, _endpoint, params, timeout=15):
            return [{"uuid": number["uuid"], "state": state} for message in params["messages"] for number in message["numbers"]]

        with patch.object(SmsApi, "_contact_iap", answer):
            self.out(notice, "text").sms_id.send()

    # ---- emails and texts that really go out, or don't ---------------------------------------------------------------------------------
    @mute_logger("odoo.addons.mail.models.mail_mail")
    def test_emails_that_really_go_out(self):
        """Odoo marks every email as failed just before it goes out. That must not stay on the notice, and a real failure must."""
        self.lena_works.work_email = "not an address"
        notice = self.sent()
        self.run_job()
        self.send_mails(notice, broken=["theo@juniperlane.example"])
        self.assertEqual(self.emails[0]["smtp_to_list"], ["owen@juniperlane.example"])
        self.assertEqual(self.told(notice, self.owen_works), ("In Odoo, email", ""))
        self.assertIn("Mailbox is full", self.told(notice, self.theo_works)[1])
        self.assertIn("The email didn't get out", self.told(notice, self.lena_works)[1], "Odoo keeps this reason to itself, without a word about the state")
        theirs = self.line(notice, self.theo_works).message_ids.mail_id
        theirs.state = "outgoing"  # the administrator sends it again
        self.send_mails(notice)
        self.assertEqual(self.told(notice, self.theo_works), ("Email", ""))

    def test_texts_that_really_go_out(self):
        self.company.notice_texts = "on"
        self.say_yes(self.theo_works)
        notice = self.sent_at(NOON, by_text=True, by_email=False)
        self.run_job(NOON)
        self.send_texts(notice, "insufficient_credit")
        self.assertIn("Insufficient Credit", self.told(notice, self.theo_works)[1])
        self.out(notice, "text").sms_id.state = "outgoing"
        self.out(notice, "text").sms_id.to_delete = False
        self.send_texts(notice, "success")
        self.assertEqual(self.told(notice, self.theo_works), ("Text", ""), "Paid, and sent again")

    def test_a_text_that_never_arrived(self):
        """The service takes it, and an hour later it reports that nobody got it: a landline, or a phone that is gone."""
        self.company.notice_texts = "on"
        self.say_yes(self.theo_works)
        notice = self.sent_at(NOON, by_text=True, by_email=False)
        self.run_job(NOON)
        uuid = self.out(notice, "text").sms_id.uuid
        self.send_texts(notice, "success")
        tracker = self.env["sms.tracker"].search([("sms_uuid", "=", uuid)])
        self.assertEqual(self.told(notice, self.theo_works), ("Text", ""))
        tracker._action_update_from_provider_error("not_delivered")
        self.assertIn("Not Delivered", self.told(notice, self.theo_works)[1])
        tracker._action_update_from_sms_state("sent")
        self.assertEqual(self.told(notice, self.theo_works), ("Text", ""), "It got through after all")

    # ---- "They were told less than 4 hours ago" ----------------------------------------------------------------------------------------
    def test_nothing_had_reached_them(self):
        """Nothing reached Caleb. Dana adds his address, and he gets it at once, and not as a reminder of something he never got."""
        notice = self.sent()
        self.run_job()
        self.assertFalse(self.line(notice, self.caleb_works).told_on)
        self.caleb_works.work_email = "caleb@juniperlane.example"
        self.assertEqual(notice.action_remind()["params"]["message"], "Reminded: Caleb Stone.")
        self.run_job()
        self.assertEqual(self.env["mail.mail"].search([("email_to", "like", "caleb@")]).subject, "The back gate stays locked")
        with self.assertRaisesRegex(UserError, "less than 4 hours ago"):
            notice.action_remind()

    def test_the_mail_server_was_down(self):
        """What didn't get out counts for nothing. Owen and Lena have it in Odoo, Theo has nothing."""
        notice = self.sent()
        self.run_job()
        self.out(notice, "email").mail_id.write({"state": "exception", "failure_reason": "Connection refused"})
        self.assertEqual(notice.action_remind()["params"]["message"], "Reminded: Theo Banks. Nothing reaches Caleb Stone. Please tell them yourself.")
        self.run_job()
        self.assertEqual(self.told(notice, self.theo_works), ("Email", ""))
        with self.assertRaisesRegex(UserError, "less than 4 hours ago"):
            notice.action_remind()

    # ---- a login that opens nothing ----------------------------------------------------------------------------------------------------
    def test_a_login_that_opens_nothing(self):
        """Owen's login is switched off, and Lena only has one for the portal. Neither of them sees the line at the top of Odoo."""
        self.owen.active = False
        self.lena.group_ids = self.env.ref("base.group_portal")
        notice = self.write_notice(by_email=False)
        self.assertEqual((notice.with_login, notice.unreached), (0, "Caleb Stone, Lena Marsh, Owen Pryce, Theo Banks"))
        notice.action_send()
        self.assertEqual(self.told(notice, self.owen_works), ("", "Nothing reaches them. Tell them yourself."))

        # So Dana may write down what Owen says about texts. But once his login works again, only he can say it
        self.company.notice_texts = "on"
        page = self.owen_works.with_user(self.dana).with_context(allowed_company_ids=self.company.ids)
        self.assertFalse(page.notice_login)
        texts = self.env["staff.notice.texts"].with_user(self.dana).browse(page.action_notice_texts()["res_id"])
        texts.number = HERS
        texts.action_yes()
        texts.action_right()
        self.assertTrue(page.notice_yes)
        self.assertEqual(self.write_notice(by_text=True).text_people, 1)
        self.owen.active = True
        page.invalidate_recordset()
        self.assertEqual((page.notice_login, page.notice_yes, self.write_notice(by_text=True).text_people), (True, False, 0))
        for call in (texts.action_yes, texts.action_right):  # also if the question was still open on her screen
            with self.assertRaises(AccessError):
                call()

    # ---- a text at night ---------------------------------------------------------------------------------------------------------------
    def test_whose_clock(self):
        """The person's, or else the company's, and only then that of whoever wrote it. Half past eight in New York is half past seven in Chicago."""
        self.company.write({"notice_texts": "on", "tz": "America/New_York"})
        self.say_yes(self.owen_works, self.theo_works)
        self.theo_works.tz = "UTC"  # what Odoo writes if nobody has set it
        now = utc(2026, 12, 23, 13, 30)
        notice = self.sent_at(now, by_text=True)
        self.run_job(now)
        self.assertEqual({one.reader_id.employee_id: one.state for one in self.out(notice, "text")}, {self.owen_works: "waiting", self.theo_works: "sent"})
        self.assertIn("Dec 28, 8:30", self.line(notice, self.theo_works)._page_values()["until"], "The same clock on the page and in the email")

    def test_over_before_the_morning(self):
        """A text waits for the morning, and the notice ends before. Dana is told before she sends it, and afterwards in the list."""
        self.company.notice_texts = "on"
        self.say_yes(self.theo_works)
        early, morning = utc(2026, 12, 23, 12, 0), utc(2026, 12, 23, 14, 0)
        with self.at(NIGHT):
            notice = self.write_notice(by_text=True, by_email=False, until=early)
            self.assertEqual((notice.text_people, notice.texts, notice.too_late, notice.unreached), (0, 0, "Theo Banks", "Caleb Stone"))
            notice.action_send()
        self.run_job(NIGHT)
        with self.at(NIGHT):
            self.assertIn("the notice is over by then", self.told(notice, self.theo_works)[1])
            with self.assertRaisesRegex(UserError, "Nothing reaches .*Theo Banks"):
                self.line(notice, self.owen_works).read_on = self.line(notice, self.lena_works).read_on = NIGHT
                notice.action_remind()
            notice.until = morning + timedelta(hours=3)  # a later end, and it goes out after all
            self.assertIn("ext on Wed, Dec 23, 8:00", self.told(notice, self.theo_works)[0].replace("\u202f", " "))
        self.run_job(morning + timedelta(minutes=1))
        self.assertEqual(self.out(notice, "text").state, "sent")

    def test_one_text_in_the_morning(self):
        """Reminded at night, while the first text still waits: in the morning there is one, not two."""
        self.company.notice_texts = "on"
        self.say_yes(self.theo_works)
        notice = self.sent_at(NIGHT, by_text=True, by_email=False)
        self.run_job(NIGHT)
        with self.at(NIGHT + timedelta(hours=5)):
            notice.action_remind()
        self.run_job(utc(2026, 12, 23, 15, 0))
        self.assertEqual(self.out(notice, "text").mapped("state"), ["sent", "dropped"])

    # ---- where a link went, and whose login it was --------------------------------------------------------------------------------------
    def read_where(self, notice, person):
        self.line(notice, person).invalidate_recordset()
        return self.line(notice, person).with_user(self.dana).read_where

    def test_where_the_link_went(self):
        """A manager can have somebody's link sent to an address of her own, and confirm as them. That can't be hidden."""
        self.owen_works.work_email = "dana+owen@juniperlane.example"
        notice = self.sent()
        self.run_job()
        self.owen_works.work_email = "owen@juniperlane.example"  # and she puts it back
        self.reader._find(self.line(notice, self.owen_works).key)._confirm(1, "link")
        self.assertEqual(self.read_where(notice, self.owen_works), "With the link, sent to dana+owen@juniperlane.example")
        self.line(notice, self.lena_works).with_user(self.lena).confirm(1)
        self.assertEqual(self.read_where(notice, self.lena_works), "In Odoo")
        with self.assertRaises(AccessError):
            self.line(notice, self.owen_works).with_user(self.owen).read(["read_where"])

        # Changing the words afterwards doesn't cover it up either: the link in the first email leads to the new ones as well
        notice.action_change()
        notice.name = "The front gate stays locked"
        notice.action_send_change()
        self.run_job()
        self.reader._find(self.line(notice, self.owen_works).key)._confirm(2, "link")
        self.assertEqual(self.read_where(notice, self.owen_works), "With the link, sent to dana+owen@juniperlane.example, owen@juniperlane.example")
        self.assertEqual(notice.earlier_ids.filtered("read_on").filtered(lambda line: line.employee_id == self.owen_works).read_where, "With the link, sent to dana+owen@juniperlane.example")

    def test_a_borrowed_login(self):
        """Dana puts her own login behind Owen's file, confirms, and puts his back."""
        running, over = self.sent(), self.sent()
        self.dana_works.user_id = False
        self.owen_works.user_id = self.dana
        for notice in (running, over):
            self.assertEqual(self.line(notice, self.owen_works).with_user(self.dana).confirm(1), "done")
        over.action_end()
        self.owen_works.user_id = self.owen
        self.assertFalse(self.line(running, self.owen_works).read_on, "Owen is asked himself")
        self.assertEqual(self.read_where(over, self.owen_works), "In Odoo, as dana@juniperlane.example")

    def test_a_first_login_takes_nothing_away(self):
        """Theo gets a login after months without. What he had confirmed until then stays, and so does it when somebody's login is taken away."""
        over, running = self.sent(), self.sent()
        for notice in (over, running):
            self.line(notice, self.theo_works)._confirm(1, "link")
        self.line(running, self.owen_works).with_user(self.owen).confirm(1)
        over.action_end()
        self.owen_works.user_id = False
        self.theo_works.user_id = self.env["res.users"].create({"name": "Theo Banks", "login": "theo-notices", "company_id": self.company.id, "company_ids": [(6, 0, self.company.ids)]})
        self.assertTrue(self.line(over, self.theo_works).read_on)
        self.assertFalse(self.line(running, self.theo_works).read_on, "He is asked once more about what still counts")
        self.assertTrue(self.line(running, self.owen_works).read_on)

    def test_a_yes_to_texts_belongs_to_one_login(self):
        """Dana takes Owen's login away, writes down a yes with a number of her own, and gives him his login back."""
        self.company.notice_texts = "on"
        self.say_yes(self.owen_works)
        owen, other = self.owen_works.with_user(self.dana).with_context(allowed_company_ids=self.company.ids), self.env["resource.resource"].with_user(self.dana)
        spare = other.create({"name": "Spare", "user_id": self.owen.id, "company_id": self.company.id})
        own = owen.resource_id
        ways = {
            "on the page of the employee": lambda login: owen.write({"user_id": login}),
            "past that page": lambda login: own.write({"user_id": login}),
            "with another file behind it": lambda login: owen.write({"resource_id": spare.id}) if login else own.write({"user_id": False}),
        }
        for what, change in ways.items():
            with self.subTest(what):
                change(False)
                self.assertFalse(owen.notice_number, "His own yes is gone")
                page = self.env["staff.notice.texts"].with_user(self.dana).browse(owen.action_notice_texts()["res_id"])
                page.number = HERS
                page.action_yes()
                page.action_right()
                self.assertEqual(self.write_notice(by_text=True).text_people, 1)
                change(self.owen.id)
                self.assertEqual(owen.user_id, self.owen)
                self.assertFalse(owen.notice_yes)
                notice = self.sent_at(NOON, by_text=True)
                self.run_job(NOON)
                self.assertFalse(self.out(notice, "text"))
        self.assertFalse(self.env["sms.sms"].search([("number", "=", HERS)]))

    def test_taken_off(self):
        """When the package is taken off, its links lead nowhere. What still waits in Odoo's own lists must not go out any more, and nothing else is touched."""
        self.company.notice_texts = "on"
        self.say_yes(self.lena_works)
        other = self.env["mail.mail"].create({"subject": "Our new hours", "email_to": "theo@juniperlane.example"})
        other_text = self.env["sms.sms"].create({"number": "+15125550122", "body": "Our new hours"})
        notice = self.sent_at(NOON, by_text=True)
        self.run_job(NOON)
        mails, texts = self.out(notice, "email").mail_id, self.out(notice, "text").sms_id
        mails[0].state = "exception"  # somebody could press Retry
        self.assertEqual((len(mails), len(texts), set(texts.mapped("state"))), (3, 1, {"outgoing"}))
        uninstall_hook(self.env)
        self.assertEqual((set(mails.mapped("state")), texts.state), ({"cancel"}, "canceled"))
        self.assertEqual((other.state, other_text.state), ("outgoing", "outgoing"))
