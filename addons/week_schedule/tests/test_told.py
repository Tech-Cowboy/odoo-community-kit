from datetime import timedelta

from odoo.exceptions import AccessError
from odoo.tests import HttpCase, freeze_time, new_test_user, tagged
from odoo.tools import html2plaintext

from .common import WeekCase


@tagged("post_install", "-at_install")
class TestTold(WeekCase):
    """Who hears what. Owen has a login, Lena an email address, and Theo neither."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["week.told"].search([]).unlink()
        cls.lena.work_email = "lena@nursery.example"
        cls.theo = cls.env["hr.employee"].create({"name": "Theo Banks", "work_email": False})
        cls.boss = new_test_user(cls.env, "week_boss", groups="base.group_user,hr.group_hr_user", name="Dana Whitlock", email="dana@nursery.example")
        cls.dana = cls.env["hr.employee"].create({"name": "Dana Whitlock", "user_id": cls.boss.id})
        cls.theirs = cls.week.with_user(cls.boss)

    def news(self, first=None):
        return {one["name"]: [line["what"] for line in one["lines"]] for one in self.theirs.news(first or self.monday)}

    def tell(self, words="", first=None):
        """Who got what: {name or address: text of the message}"""
        last, mail = self.env["mail.message"].search([], order="id desc", limit=1).id or 0, self.env["mail.mail"].search([], order="id desc", limit=1).id or 0
        answer = self.theirs.tell(first or self.monday, words)
        sent = {message.partner_ids.name: message for message in self.env["mail.message"].search([("id", ">", last), ("message_type", "=", "user_notification")])}
        for one in self.env["mail.mail"].search([("id", ">", mail), ("email_to", "!=", False)]):
            sent[one.email_to] = one
        self.assertEqual(answer["sent"], len(sent))
        return {name: f"{one.subject}\n{html2plaintext(one.body)}" for name, one in sent.items()}, answer["left"]

    def test_first_time(self):
        self.shift(0, people=self.owen | self.lena, needed=2)
        self.shift(1, people=self.owen, note="Bring the ladder")
        self.shift(2, people=self.theo)
        self.shift(3)  # nobody yet
        self.assertEqual(self.news(), {"Owen": ["new", "new"], "Lena": ["new"], "Theo Banks": ["new"]})
        self.assertEqual(self.theirs.news_count(self.monday), 2, "nothing can be sent to Theo")
        sent, left = self.tell("Please wear boots")
        self.assertEqual((set(sent), left), ({self.user.partner_id.name, "Lena <lena@nursery.example>"}, ["Theo Banks"]))
        owens = sent[self.user.partner_id.name]
        for words in ("Your shifts, ", "Please wear boots", "9:00", "Bring the ladder", "/odoo/week-schedule", "Talk to Dana Whitlock"):
            self.assertIn(words, owens, words)
        self.assertNotIn("· New", owens, "everything is new the first time, so nothing is marked")
        self.assertNotIn("/odoo/", sent["Lena <lena@nursery.example>"], "no login, no link")
        self.assertEqual(self.news(), {"Theo Banks": ["new"]}, "he still doesn't know")
        self.assertEqual(self.tell(), ({}, ["Theo Banks"]), "pressed twice")

    def test_what_changed(self):
        stays, moves, gone, renamed = (self.shift(day, people=self.owen) for day in range(4))
        self.tell()
        moves.write({"start": moves.start + timedelta(hours=2), "stop": moves.stop + timedelta(hours=2)})
        gone.employee_ids = self.lena
        renamed.name = "Greenhouse"
        new = self.shift(4, people=self.owen)
        self.assertEqual(self.news(), {"Owen": ["moved", "gone", "changed", "new"], "Lena": ["new"]})
        sent, _left = self.tell()
        text = sent[self.user.partner_id.name]
        for words in ("Your shifts have changed", "Moved, was", "You don't work these any more", "Changed", "New"):
            self.assertIn(words, text)
        self.assertEqual(self.news(), {})
        new.unlink()
        self.assertEqual(self.news(), {"Owen": ["gone"]})
        self.tell()
        self.assertEqual(self.env["week.told"].search([("employee_id", "=", self.owen.id)]).mapped("shift"), [stays.id, moves.id, renamed.id])

    def test_into_another_week(self):
        """Told once, in whichever of the two weeks the manager stands."""
        shift, later = self.shift(0, people=self.owen), self.monday + timedelta(days=7)
        self.tell()
        shift.write({"start": shift.start + timedelta(days=7), "stop": shift.stop + timedelta(days=7)})
        self.assertEqual((self.news(), self.news(later)), ({"Owen": ["moved"]}, {"Owen": ["moved"]}))
        self.tell(first=later)
        self.assertEqual((self.news(), self.news(later)), ({}, {}))

    def test_whoever_signs_up_knows(self):
        """No message about what they did themselves. If a manager changes it afterwards, there is one."""
        shift = self.shift(1, is_open=True)
        shift.with_user(self.user).action_take()
        self.assertEqual(self.news(), {})
        shift.with_user(self.user).action_drop()
        self.assertEqual(self.news(), {})
        shift.with_user(self.user).action_take()
        shift.employee_ids = False
        self.assertEqual(self.news(), {"Owen": ["gone"]})

    def test_not_to_themselves(self):
        self.shift(1, people=self.dana)
        self.assertEqual((self.news(), self.theirs.news_count(self.monday)), ({"Dana Whitlock": ["new"]}, 0))
        self.assertEqual(self.tell(), ({}, []))
        self.assertEqual(self.news(), {})

    def test_what_is_over(self):
        """In the middle of the week, only what is still to come counts."""
        self.shift(0, people=self.owen)
        self.shift(4, people=self.owen)
        with freeze_time(self.week._at(self.monday + timedelta(days=2), 12)):
            self.assertEqual(self.news(), {"Owen": ["new"]})
        with freeze_time(self.week._at(self.monday + timedelta(days=8), 12)):
            self.assertEqual(self.news(), {})

    def test_who_may(self):
        self.shift(1, people=self.owen)
        for ask in (lambda week: week.news(self.monday), lambda week: week.news_count(self.monday), lambda week: week.tell(self.monday)):
            with self.assertRaises(AccessError):
                ask(self.week.with_user(self.user))
        with self.assertRaises(AccessError):
            self.env["week.told"].with_user(self.user).search([])

    def test_other_companies(self):
        """A manager of one company sends nothing to people of another."""
        other = self.env["res.company"].create({"name": "Another Nursery"})
        hers = self.env["hr.employee"].create({"name": "Mia", "work_email": "mia@other.example", "company_id": other.id})
        self.shifts.with_company(other).create({"name": "Desk", "start": self.week._at(self.monday, 9), "stop": self.week._at(self.monday, 17), "employee_ids": [(6, 0, hers.ids)], "company_id": other.id})
        self.assertEqual(self.news(), {})

    def test_old_ones_go(self):
        self.shift(0, people=self.owen)
        self.tell()
        with freeze_time(self.week._at(self.monday + timedelta(days=45))):
            self.env["week.told"]._gc_over()
        self.assertFalse(self.env["week.told"].search([("employee_id", "=", self.owen.id)]))


@tagged("post_install", "-at_install")
class TestPaper(WeekCase, HttpCase):

    def test_the_week_on_paper(self):
        """Everybody with a login may print what they see. The columns are the days, by the company's clock."""
        self.shift(0, people=self.owen, note="Ladder <b>")
        self.shift(0, start=22, stop=30, people=self.lena, name="Night watch")
        self.shift(5, needed=3, name="Market")
        self.authenticate("week_staff", "week_staff")
        page = self.url_open(f"/week_schedule/print/{self.monday + timedelta(days=3)}")
        self.assertEqual(page.status_code, 200)
        for words in ("<!DOCTYPE html>", "Owen", "9:00", "Ladder &lt;b&gt;", "Night watch", "Still to fill", "Market, 3 people", "8 h"):
            self.assertIn(words, page.text, words)
        paper = self.week._paper(self.monday)
        self.assertEqual([[len(day) for day in person["days"]] for person in paper["people"]], [[1, 0, 0, 0, 0, 0, 0]] * 2 if paper["days"][0]["name"] == "Mon" else [[0, 1, 0, 0, 0, 0, 0]] * 2)
        self.assertEqual(self.url_open("/week_schedule/print/yesterday").status_code, 404)

    def test_only_own_companies(self):
        other = self.env["res.company"].create({"name": "Another Nursery"})
        self.authenticate("week_staff", "week_staff")
        page = self.url_open(f"/week_schedule/print/{self.monday}?companies={other.id}-x-{self.env.company.id}")
        self.assertNotIn("Another Nursery", page.text)
        self.assertIn(self.env.company.name, page.text)
