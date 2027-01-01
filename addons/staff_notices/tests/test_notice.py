"""Writing, sending, planning and taking down. And what a notice doesn't let anybody do."""
from datetime import timedelta
from unittest.mock import patch

from psycopg2 import IntegrityError, OperationalError

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, TransactionCase, tagged
from odoo.tools import mute_logger

from .common import NOON, People


@tagged("post_install", "-at_install")
class TestNotice(People, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._people()

    # ---- writing -----------------------------------------------------------------------------------------------------------------------
    def test_the_page_says_whom_it_reaches(self):
        page = Form(self.env["staff.notice"].with_user(self.dana).with_company(self.company))
        page.name = "The back gate stays locked"
        self.assertEqual((page.people, page.with_login, page.emails, page.texts), (4, 2, 3, 0), "Everybody but Dana, who writes it")
        self.assertEqual(page.unreached, "Caleb Stone")
        page.by_email = False
        self.assertEqual((page.emails, page.unreached), (0, "Caleb Stone, Theo Banks"))
        page.who = "departments"
        page.department_ids.add(self.room)
        self.assertEqual(page.people, 1, "Owen is in a department inside of that one")
        page.who = "some"
        page.employee_ids.add(self.dana_works)
        self.assertEqual(page.people, 1, "To try it out, Dana can send one to herself")
        self.assertTrue(page.until, "Not forever, unless somebody wants that")

    def test_send(self):
        notice = self.write_notice()
        self.assertFalse(notice.sudo().reader_ids)
        notice.action_send()
        self.assertEqual((notice.status, notice.asked, notice.done, notice.missing), ("out", 4, 0, 4))
        self.assertEqual(notice.version_id.name, notice.name)
        lines = notice.sudo().reader_ids
        self.assertEqual(lines.employee_id, self.owen_works + self.lena_works + self.theo_works + self.caleb_works)
        self.assertEqual(len(set(lines.mapped("key"))), 4, "One key for one person")
        self.assertTrue(all(len(line.key) >= 22 for line in lines))
        notice.action_send()  # a second click
        self.assertEqual((len(notice.sudo().reader_ids), len(notice.version_ids)), (4, 1))

    def test_no_title(self):
        """The page asks for one. A program that talks to Odoo directly has to be asked as well."""
        self.env["res.lang"]._activate_lang("es_MX")
        draft, running = self.write_notice(), self.sent()
        running.action_change()
        for call in (lambda: self.write_notice(name=""), lambda: self.write_notice(name=" \n\u00a0"), lambda: draft.write({"name": " "}), lambda: running.write({"name": ""}),
                     lambda: draft.update_field_translations("name", {"es_MX": " "}), lambda: draft.copy({"name": ""})):
            with self.assertRaisesRegex(UserError, "title"):
                call()
        self.assertEqual({draft.name, running.name, running.version_id.name}, {"The back gate stays locked"})

    def test_send_needs_somebody_and_some_time(self):
        with self.assertRaisesRegex(UserError, "Nobody would get this"):
            self.write_notice(who="departments").action_send()
        with self.assertRaisesRegex(UserError, "over before it starts"):
            self.write_notice(until=fields.Datetime.now() - timedelta(hours=1)).action_send()
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            now = fields.Datetime.now()
            self.write_notice(start=now + timedelta(days=2), until=now + timedelta(days=1)).flush_recordset()

    def test_planned(self):
        """Nobody can find it before its time, and then it goes out by itself."""
        start = (fields.Datetime.now() + timedelta(days=1)).replace(microsecond=0)
        notice = self.write_notice(start=start, until=start + timedelta(days=2))
        notice.action_send()
        self.assertEqual(notice.status, "planned")
        self.run_job()
        self.assertFalse(notice.sudo().reader_ids)
        self.assertTrue(self.env["ir.cron.trigger"].search([("cron_id", "=", self.env.ref("staff_notices.cron_notices").id), ("call_at", "=", start)]))
        self.run_job(start + timedelta(seconds=5))
        self.assertEqual(len(notice.sudo().reader_ids), 4)
        again = self.write_notice(start=start, until=start + timedelta(days=2))
        again.action_send()
        again.action_end()
        self.assertEqual((again.status, len(again.version_ids)), ("draft", 0), "What nobody has seen is a draft again")

    def test_over(self):
        notice = self.sent()
        line = self.line(notice, self.owen_works)
        self.assertTrue(self.reader.with_user(self.owen).waiting())
        notice.action_end()
        self.assertEqual(notice.status, "over")
        self.assertFalse(self.reader.with_user(self.owen).waiting())
        self.assertEqual(line.with_user(self.owen).confirm(1), "over")
        self.assertFalse(line.read_on)
        self.assertEqual(line.with_user(self.owen).state, "over")
        with self.assertRaisesRegex(UserError, "running"):
            notice.action_remind()
        self.assertFalse(self.reader._find(line.key))
        notice.until = fields.Datetime.now() + timedelta(days=1)
        self.assertEqual((notice.status, self.reader._find(line.key)), ("out", line), "A new end, and it runs again, with the links that people have")
        self.assertEqual(line.with_user(self.owen).confirm(1), "done")

    # ---- who is new, and who left -------------------------------------------------------------------------------------------------------
    def test_somebody_new_gets_what_still_counts(self):
        running = self.sent()
        for_shop = self.sent(who="departments", department_ids=[(6, 0, self.shop.ids)])
        over = self.sent()
        over.action_end()
        user, works = self._person("Priya Nand", self.room, "base.group_user")
        self.run_job()
        self.assertEqual(works, works & running.sudo().reader_ids.employee_id)
        self.assertFalse(self.line(for_shop, works) or self.line(over, works))
        self.assertEqual(len(self.reader.with_user(user).waiting()), 1)
        works.department_id = self.shop
        self.run_job()
        self.assertEqual(len(self.line(for_shop, works)), 1)
        self.run_job()
        self.assertEqual(len(running.sudo().reader_ids.filtered(lambda line: line.employee_id == works)), 1, "Only once")

    def test_the_job_goes_on_when_somebody_changes_a_notice(self):
        """A manager saves one of them at this very moment. The emails of all of them still go out, and that one gets its turn right after."""
        other, busy = self.sent(), self.sent()
        works, original = self._employee("Priya Nand", self.room), self.registry["staff.notice"]._first_come
        waiting = [("cron_id", "=", self.env.ref("staff_notices.cron_notices").id)]
        self.env["ir.cron.trigger"].search(waiting).unlink()

        def first_come(notice, vals):
            if notice == busy:
                raise OperationalError("could not serialize access due to concurrent update")
            original(notice, vals)

        with patch.object(self.registry["staff.notice"], "_first_come", first_come):
            self.run_job()
        self.assertEqual((len(self.line(other, works)), len(self.line(busy, works))), (1, 0))
        self.assertEqual(set(self.out(busy, "email").mapped("state")), {"sent"})
        self.assertTrue(self.env["ir.cron.trigger"].search(waiting), "Not only an hour later")
        self.run_job()
        self.assertEqual(len(self.line(busy, works)), 1)

    def test_who_left_is_not_missing(self):
        notice = self.sent()
        self.line(notice, self.lena_works).with_user(self.lena).confirm(1)
        (self.lena_works + self.caleb_works).active = False
        notice.invalidate_recordset()
        self.assertEqual((notice.asked, notice.done, notice.missing), (3, 1, 2), "Lena had read it. Caleb hadn't, and nobody waits for him any more")
        self.assertNotIn(self.caleb_works, notice.missing_ids.employee_id)

    # ---- reminding ---------------------------------------------------------------------------------------------------------------------
    def test_remind_only_who_is_missing_and_not_too_often(self):
        notice = self.sent()
        self.line(notice, self.owen_works).with_user(self.owen).confirm(1)
        with self.assertRaisesRegex(UserError, "less than 4 hours ago"):
            notice.action_remind()
        notice.sudo().missing_ids.told_on = fields.Datetime.now() - timedelta(hours=5)
        self.line(notice, self.theo_works).told_on = fields.Datetime.now() - timedelta(hours=1)
        said = notice.action_remind()["params"]["message"]
        self.assertEqual(said, "Reminded: Lena Marsh. Nothing reaches Caleb Stone. Please tell them yourself.")
        self.assertEqual({line.employee_id: line.reminders for line in notice.sudo().reader_ids}, {self.owen_works: 0, self.lena_works: 1, self.theo_works: 0, self.caleb_works: 0})
        self.assertTrue(self.reader.with_user(self.lena).waiting()[0]["reminder"])
        with self.assertRaisesRegex(UserError, "less than 4 hours ago"):
            notice.action_remind()
        (self.line(notice, self.lena_works) + self.line(notice, self.theo_works)).read_on = fields.Datetime.now()
        notice.invalidate_recordset()
        with self.assertRaisesRegex(UserError, "Nothing reaches Caleb Stone"):
            notice.action_remind()
        self.line(notice, self.caleb_works).read_on = fields.Datetime.now()
        notice.invalidate_recordset()
        with self.assertRaisesRegex(UserError, "Everybody has read it"):
            notice.action_remind()

    def test_it_reminds_by_itself(self):
        """Every day at the same time, by email too, never at night, five times at most, and nobody who has read it."""
        notice = self.sent_at(NOON + timedelta(minutes=10), until=NOON + timedelta(days=20), remind="day")
        self.run_job(NOON + timedelta(minutes=10))
        with self.at(NOON + timedelta(minutes=20)):
            self.line(notice, self.owen_works).with_user(self.owen).confirm(1)
        counts = lambda: [self.line(notice, person).reminders for person in (self.owen_works, self.lena_works, self.theo_works, self.caleb_works)]  # noqa: E731
        self.run_job(NOON + timedelta(hours=20))
        self.assertEqual(counts(), [0, 0, 0, 0], "Not before a day has passed")
        self.run_job(NOON + timedelta(days=1, hours=11))
        self.assertEqual(counts(), [0, 0, 0, 0], "Eleven at night is no time for it")
        self.run_job(NOON + timedelta(days=1))
        self.assertEqual(counts(), [0, 1, 1, 0], "Caleb can't be reached, so nobody counts him as reminded")
        self.assertEqual(self.env["mail.mail"].search_count([("email_to", "like", "theo@"), ("subject", "like", "Reminder")]), 1)
        self.caleb_works.work_email = "caleb@juniperlane.example"
        for day in range(2, 12):
            self.run_job(NOON + timedelta(days=day))
            self.run_job(NOON + timedelta(days=day, minutes=5))
        self.assertEqual(counts(), [0, 5, 5, 5])
        self.assertEqual(self.env["mail.mail"].search_count([("email_to", "like", "caleb@")]), 6, "First the notice itself, then five reminders")

    def test_how_often_can_be_changed_later(self):
        notice = self.sent_at(NOON, until=NOON + timedelta(days=20))
        self.run_job(NOON + timedelta(days=3))
        self.assertEqual(self.line(notice, self.lena_works).reminders, 0, "Without the setting it only happens with the button")
        notice.remind = "two"
        self.run_job(NOON + timedelta(days=4))
        self.run_job(NOON + timedelta(days=5))
        self.assertEqual(self.line(notice, self.lena_works).reminders, 1)
        with self.assertRaises(AccessError):
            notice.with_user(self.lena).remind = "day"

    # ---- what stays as it was ----------------------------------------------------------------------------------------------------------
    def test_what_was_sent_does_not_change(self):
        notice = self.sent()
        for vals in ({"name": "Something else"}, {"body": "?"}, {"who": "some"}, {"by_text": True}, {"state": "draft"}, {"author_id": self.owen.id}, {"version_id": False},
                     {"start": fields.Datetime.now()}, {"reader_ids": [(5,)]}, {"changing": True}, {"done_ids": [(5,)]}):
            with self.subTest(vals), self.assertRaises((UserError, AccessError)), self.env.cr.savepoint():
                notice.write(vals)
        with self.assertRaises(UserError):
            notice.update_field_translations("name", {"en_US": "Something else"})
        self.assertEqual(notice.version_id.name, "The back gate stays locked")

    def test_a_new_one_is_a_draft_of_whoever_writes_it(self):
        notice = self.write_notice(state="out", author_id=self.owen.id, changing=True, reader_ids=[(0, 0, {"employee_id": self.owen_works.id})])
        self.assertEqual((notice.state, notice.author_id, notice.changing, len(notice.reader_ids)), ("draft", self.dana, False, 0))
        notice = self.env["staff.notice"].with_user(self.dana).with_context(allowed_company_ids=self.company.ids, default_state="out", default_author_id=self.owen.id).create({"name": "?"})
        self.assertEqual((notice.state, notice.author_id), ("draft", self.dana))
        copy = self.sent().copy()
        self.assertEqual((copy.state, copy.version_id.id, len(copy.reader_ids)), ("draft", False, 0))

    def test_not_deleted_once_somebody_has_confirmed(self):
        notice = self.sent()
        line = self.line(notice, self.owen_works)
        line.with_user(self.owen).confirm(1)
        with self.assertRaisesRegex(UserError, "can't be deleted"):
            notice.unlink()
        self.sent().unlink()  # nobody had read this one

    # ---- several companies ---------------------------------------------------------------------------------------------------------------
    def test_companies(self):
        notice = self.sent()
        alex = self.env["res.users"].create({"name": "Alex Juniper", "login": "alex-notices", "company_id": self.other.id, "company_ids": [(6, 0, self.other.ids)],
                                             "group_ids": [(6, 0, self.env.ref("hr.group_hr_user").ids)]})
        theirs = notice.with_user(alex).with_context(allowed_company_ids=self.other.ids)
        self.assertFalse(theirs.search([("id", "=", notice.id)]))
        for call in (lambda: theirs.read(["name"]), theirs.action_remind, theirs.action_end, lambda: notice.reader_ids[0].with_user(alex).with_context(allowed_company_ids=self.other.ids).read(["read_on"]),
                     lambda: notice.sudo().reader_ids[0].with_user(alex).with_context(allowed_company_ids=self.other.ids).action_new_link()):
            with self.assertRaises(AccessError):
                call()
        with self.assertRaises((AccessError, UserError)):
            self.write_notice().company_id = self.other
        with self.assertRaisesRegex(UserError, "Nobody"):
            self.write_notice(user=alex).action_send()  # nobody works there, and the people of the other company aren't asked

    def test_somebody_who_works_in_two_companies(self):
        """What the strip shows doesn't depend on which company is chosen at the moment."""
        self.owen.company_ids += self.other
        self.env["hr.employee"].create({"name": "Owen Pryce", "user_id": self.owen.id, "company_id": self.other.id})
        self.sent()
        waiting = self.reader.with_user(self.owen).with_context(allowed_company_ids=self.other.ids).waiting()
        self.assertEqual(len(waiting), 1)
        self.assertEqual(self.reader.browse(waiting[0]["id"]).with_user(self.owen).with_context(allowed_company_ids=self.other.ids).confirm(1), "done")

    def test_300_people(self):
        """Sending takes a moment, and the emails go out in portions behind the scenes."""
        self.env["hr.employee"].create([{"name": f"Helper {number}", "company_id": self.company.id, "work_email": f"helper{number}@juniperlane.example"} for number in range(300)])
        notice = self.sent()
        self.assertEqual(notice.asked, 304)
        self.assertFalse(self.out(notice, "email").mail_id, "Nobody waits for the emails while the page is loading")
        self.run_job()
        messages = self.out(notice, "email")
        self.assertEqual((len(messages), set(messages.mapped("state"))), (303, {"sent"}))
        self.assertGreater(len(self.saved), 6)
        self.assertEqual(self.saved[-1][1], 0)
        self.run_job()
        self.assertEqual(len(self.out(notice, "email")), 303)
