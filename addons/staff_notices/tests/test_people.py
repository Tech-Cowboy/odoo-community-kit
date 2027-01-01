"""What everybody else can do: read their own notices, confirm them, and nothing more. Also past the pages, with a program."""
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from .common import YES, People


@tagged("post_install", "-at_install")
class TestPeople(People, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._people()

    def test_read_and_confirm(self):
        notice = self.sent()
        mine = self.reader.with_user(self.owen).search([])
        self.assertEqual((len(mine), mine.name, mine.body, mine.author, mine.state), (1, notice.name, notice.body, "Dana Whitlock", "open"))
        waiting = self.reader.with_user(self.owen).waiting()
        self.assertEqual([one["id"] for one in waiting], mine.ids)
        self.assertEqual(mine.confirm(waiting[0]["number"]), "done")
        first = mine.read_on
        self.assertEqual((mine.state, mine.read_how, mine.confirm(1), mine.read_on), ("read", "odoo", "done", first), "Pressing twice counts once")
        self.assertFalse(self.reader.with_user(self.owen).waiting())
        self.assertEqual((notice.done, notice.missing), (1, 3))
        notice.action_end()
        self.assertEqual((mine.name, mine.state), (notice.name, "read"), "It stays there to look up")

    def test_nobody_confirms_for_somebody_else(self):
        line = self.line(self.sent(), self.owen_works)
        for user in (self.lena, self.dana, self.env.ref("base.user_admin")):
            for call in (lambda one: one.confirm(1), lambda one: one.with_context(seen=1).action_confirm()):
                with self.assertRaises(AccessError):
                    call(line.with_user(user))
        self.assertFalse(line.read_on)
        with self.assertRaises(ValueError):
            self.reader.with_user(self.owen).confirm(1)
        self.assertFalse(self.reader.with_user(self.owen).browse(line.id + 9999).exists())

    def test_what_staff_can_not_do(self):
        notice = self.sent()
        self.env.flush_all()
        mine, theirs = self.line(notice, self.owen_works).with_user(self.owen), self.line(notice, self.lena_works).with_user(self.owen)
        calls = {
            "read the notice with its drafts": lambda: notice.with_user(self.owen).read(["name"]), "write one": lambda: self.write_notice(user=self.owen),
            "send": notice.with_user(self.owen).action_send, "remind": notice.with_user(self.owen).action_remind, "end": notice.with_user(self.owen).action_end,
            "change": notice.with_user(self.owen).action_change, "keep": notice.with_user(self.owen).action_keep, "send a change": notice.with_user(self.owen).action_send_change,
            "read every wording": lambda: notice.version_id.with_user(self.owen).read(["name"]), "read the outbox": lambda: self.env["staff.notice.message"].with_user(self.owen).search([]),
            "read somebody's line": lambda: theirs.read(["name"]), "write that they have read it": lambda: mine.write({"read_on": "2026-01-01"}), "make a new link": mine.action_new_link,
            "see how others were told": lambda: mine.read(["told_how"]), "see their own key": lambda: mine.read(["key"]), "search by key": lambda: self.reader.with_user(self.owen).search([("key", "like", "a")]),
            "read what the notice is called on the manager's sheet": lambda: mine.read(["notice_id"]), "group by it": lambda: self.reader.with_user(self.owen).formatted_read_group([], ["notice_id"]),
            "look for words in it": lambda: self.reader.with_user(self.owen).search([("notice_id.name", "like", "a")]),
        }
        for what, call in calls.items():
            with self.subTest(what), self.assertRaises((AccessError, UserError)):
                call()
        self.assertEqual(self.reader.with_user(self.owen).search([]), mine)

    def test_not_even_a_manager_sees_a_key(self):
        """With the key, a manager could confirm as somebody else."""
        line = self.line(self.sent(), self.owen_works)
        for user in (self.dana, self.env.ref("base.user_admin")):
            with self.assertRaises(AccessError):
                line.with_user(user).read(["key"])
        self.assertNotIn("key", self.reader.with_user(self.dana).fields_get())
        self.run_job()
        self.assertNotIn(line.key, str(self.env["mail.message"].search([("body", "like", line.key)]).mapped("body")))
        self.assertFalse(self.env["mail.message"].search([("body", "like", line.key)]))

    def test_new_link(self):
        notice = self.sent()
        line = self.line(notice, self.owen_works)
        old = line.key
        line.with_user(self.dana).action_new_link()
        self.assertNotEqual(line.key, old)
        self.assertFalse(self.reader._find(old))
        self.assertEqual(self.reader._find(line.key), line)

    def test_only_a_link_that_was_sent_can_be_stopped(self):
        """Caleb never got one. Owen's is the same one after a change, also before the new email is out."""
        notice = self.sent()
        owen, caleb = self.line(notice, self.owen_works), self.line(notice, self.caleb_works)
        self.assertFalse(owen.with_user(self.dana).link_sent, "Not out yet")
        self.run_job()
        self.assertEqual((owen.with_user(self.dana).link_sent, caleb.with_user(self.dana).link_sent), (True, False))
        owen.with_user(self.owen).confirm(1)
        notice.action_change()
        notice.name = "The front gate stays locked"
        notice.action_send_change()
        self.assertTrue(self.line(notice, self.owen_works).with_user(self.dana).link_sent)

    def test_a_person_without_employee_sees_nothing(self):
        self.sent()
        guest = new_test_user(self.env, "guest-notices", "base.group_portal")
        nobody = new_test_user(self.env, "nobody-notices", "base.group_user")
        self.assertFalse(self.reader.with_user(guest).waiting() or self.reader.with_user(nobody).waiting())
        self.assertFalse(self.reader.with_user(nobody).search([]))

    def test_strip_switched_off(self):
        self.company.notice_bar = False
        notice = self.sent()
        self.assertFalse(self.reader.with_user(self.owen).waiting())
        self.assertEqual(self.reader.with_user(self.owen).search([]).state, "open", "It is still under For you")
        self.assertEqual(notice.with_login, 0)

    # ---- a yes to texts ----------------------------------------------------------------------------------------------------------------
    def test_yes_and_no(self):
        def page(user):
            return self.env["staff.notice.texts"].with_user(user).with_context(allowed_company_ids=self.company.ids)

        mine = page(self.owen).browse(page(self.owen).action_mine()["res_id"])
        self.assertTrue(mine.mine)
        mine.number = "555-01"
        with self.assertRaisesRegex(UserError, "not a complete phone number"):
            mine.action_yes()
        mine.number = "(512) 555-0121"
        mine.action_yes()
        mine.action_right()
        self.assertEqual((self.owen_works.notice_number, self.owen_works.notice_yes_by_id), ("+15125550121", self.owen))
        self.assertTrue(self.owen_works.notice_yes_on)
        mine.action_no()
        self.assertFalse(self.owen_works.notice_number or self.owen_works.notice_yes_on)
        self.env["phone.blacklist"].create({"number": "+15125550121"})
        with self.assertRaisesRegex(UserError, "list"):
            mine.action_yes()

    def test_the_number_is_shown_before_it_counts(self):
        """One wrong digit, and a stranger gets Lena's texts, with a link that confirms as her. So she sees the number once more, and only what she saw is saved."""
        def saved():
            person = self.lena_works.sudo()
            return person.notice_number, person.notice_yes, person.notice_yes_by_id

        texts = self.env["staff.notice.texts"].with_user(self.lena).with_context(allowed_company_ids=self.company.ids)
        mine, nothing = texts.browse(texts.action_mine()["res_id"]), (False, False, self.env["res.users"])
        mine.number = "512 555 0112"
        again = mine.action_yes()
        self.assertEqual((again["res_id"], again["target"], mine.shown, saved()), (mine.id, "new", "+1 512-555-0112", nothing), "Asked, and nothing saved yet")
        mine.action_wrong()
        self.assertEqual((mine.shown, mine.number, saved()), (False, "512 555 0112", nothing), "She can correct it")
        self.assertEqual(mine.action_right()["res_model"], "staff.notice.texts", "Nobody gets around the question")
        self.assertEqual((mine.shown, saved()), ("+1 512-555-0112", nothing))
        mine.number = "(512) 555-0121"
        mine.action_right()
        self.assertEqual((mine.shown, saved()), ("+1 512-555-0121", nothing), "Another number than the one she saw: asked again")
        mine.action_right()
        yes = ("+15125550121", True, self.lena)
        self.assertEqual(saved(), yes)

        # Another number later: the same question. Until it is answered, her yes is for the old one
        mine = texts.browse(texts.action_mine()["res_id"])
        mine.number = "(512) 555-0122"
        mine.action_yes()
        self.assertEqual(saved(), yes)
        mine.action_right()
        self.assertEqual(saved(), ("+15125550122", True, self.lena))

        # A phone from Mexico. Without its country, the same digits would be one in New Jersey
        mine.number = "+52 55 1234 5678"
        mine.action_yes()
        mine.action_right()
        mine = texts.browse(texts.action_mine()["res_id"])
        mine.action_yes()
        self.assertEqual((mine.shown, saved()), ("+52 55 1234 5678", ("+525512345678", True, self.lena)))

    def test_another_number_is_another_yes(self):
        """However it gets there. A yes that was said for one phone says nothing about another one."""
        self.say_yes(self.lena_works, self.theo_works)
        for person in (self.lena_works, self.theo_works):
            with self.assertRaises(UserError):
                person.with_user(self.dana).write({"notice_number": "+15125550199"})
            person.sudo().write({"notice_number": person.notice_number})
            self.assertTrue(person.notice_yes, "The same number")
            person.sudo().write({"notice_number": "+15125550199"})
            self.assertEqual((person.notice_number, person.notice_yes_on, person.notice_yes), (False, False, False))

    def test_nobody_says_yes_for_somebody_else(self):
        texts = self.env["staff.notice.texts"].with_context(allowed_company_ids=self.company.ids)
        for user, person in ((self.owen, self.lena_works), (self.owen, self.theo_works), (self.dana, self.owen_works)):
            page = texts.with_user(user).create({"employee_id": person.id, "number": "(512) 555-0121"})
            for call in (page.action_yes, page.action_right, page.action_no):
                with self.assertRaises(AccessError):
                    call()
        for vals in (YES, {"notice_yes_on": "2026-01-01"}):
            with self.assertRaises(UserError):
                self.theo_works.with_user(self.dana).write(vals)
        with self.assertRaises(UserError):
            self.env["hr.employee"].with_user(self.dana).with_context(allowed_company_ids=self.company.ids, default_notice_yes_on="2026-01-01").create({"name": "?"})
        # Theo has no login. He told Dana, and her name is kept with it
        page = texts.with_user(self.dana).browse(self.theo_works.with_user(self.dana).with_context(allowed_company_ids=self.company.ids).action_notice_texts()["res_id"])
        page.number = "(512) 555-0124"
        page.action_yes()
        self.assertFalse(self.theo_works.notice_number, "She is asked whether it is his phone")
        page.action_right()
        self.assertEqual((self.theo_works.notice_number, self.theo_works.notice_yes_by_id), ("+15125550124", self.dana))

    def test_settings(self):
        for first, last in ((20, 8), (8, 8), (-1, 8), (8, 25)):
            with self.assertRaises(UserError), self.env.cr.savepoint():
                self.company.write({"notice_text_from": first, "notice_text_to": last})
        with self.assertRaises(AccessError):
            self.company.with_user(self.dana).notice_texts = "on"
