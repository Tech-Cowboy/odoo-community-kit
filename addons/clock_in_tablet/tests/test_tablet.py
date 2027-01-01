from datetime import timedelta

from odoo import fields
from odoo.addons.clock_in_place.tests.common import CHICAGO, ClockCase
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, freeze_time, tagged
from odoo.tools import mute_logger


def plain(text):
    return text.replace("\u202f", " ").replace("\xa0", " ")


@tagged("post_install", "-at_install")
class TestTablet(ClockCase, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tablet = cls.env["clock.tablet"].create({"name": "Break room", "place_id": cls.nursery.id})
        cls.hannah, cls.omar = cls.env["hr.employee"].create([{"name": name, "attendance_manager_id": cls.dana_user.id, **cls.hired} for name in ("Hannah Cole", "Omar Haddad")])
        cls.other = cls.env["hr.employee"].create({"name": "Works next door", "company_id": cls.env["res.company"].create({"name": "Next door"}).id})

    @mute_logger("odoo.http")
    def ask(self, route, **params):
        answer = self.url_open(f"/clock/tablet/{route}", json={"jsonrpc": "2.0", "params": params}).json()
        self.env.invalidate_all()
        return answer.get("result", answer.get("error"))

    def set_up(self):
        """What the manager does on the tablet. The browser follows the link and keeps the cookie."""
        self.authenticate("dana", "danaxxxx")
        link = self.tablet.with_user(self.dana_user).action_use_this_device()["url"]
        page = self.url_open(link)
        self.assertEqual(page.status_code, 200)
        self.env.invalidate_all()
        return link

    # ------------------------------------------------------------ only this tablet
    def test_the_address_alone(self):
        """Whoever finds the address at home sees nobody and can't clock anybody in."""
        page = self.url_open("/clock/tablet")
        self.assertIn('"ready": false', page.text)
        self.assertEqual(self.ask("people"), {"gone": True})
        self.assertIn("data", self.ask("press", person=self.hannah.id, want="in"))
        self.assertFalse(self.hannah.attendance_ids)
        self.assertEqual(self.url_open(f"/clock/tablet/picture/{self.hannah.id}").status_code, 404)
        self.opener.cookies.set("clock_tablet", "guessed")
        self.assertEqual(self.ask("people"), {"gone": True})

    def test_set_up_once(self):
        link = self.set_up()
        self.assertTrue(self.tablet.ready)
        self.assertEqual(self.tablet.status, "Works")
        self.assertIn("people", self.ask("people"))
        self.assertIn("/web/login", self.url_open("/odoo").url, "the manager is logged out")
        mine = self.opener.cookies.get("clock_tablet")
        self.assertNotIn(mine, link)
        self.assertNotEqual(self.tablet.sudo().key, mine, "Odoo only knows the fingerprint")
        self.opener.cookies.clear()
        self.authenticate("dana", "danaxxxx")
        self.url_open(link)  # from the history of the browser: worth nothing any more
        self.assertEqual(self.ask("people"), {"gone": True})

    def test_lost(self):
        self.set_up()
        self.tablet.with_user(self.dana_user).action_forget()
        self.assertEqual(self.ask("people"), {"gone": True})
        self.assertEqual(self.tablet.status, "Not set up yet")

    def test_archived(self):
        """A tablet at a workplace that doesn't exist any more shows no names. Is the workplace back, so is the tablet."""
        self.set_up()
        for what in (self.nursery, self.tablet):
            what.active = False
            self.assertEqual(self.ask("people"), {"gone": True})
            self.assertIn("data", self.ask("press", person=self.hannah.id, want="in"))
            self.assertEqual(self.tablet.status, "Its workplace is archived" if what == self.nursery else "Works")
            what.active = True
            self.assertIn("people", self.ask("people"))
        self.nursery.active = False
        with self.assertRaises(UserError):
            self.tablet.with_user(self.dana_user).action_use_this_device()

    def test_who_sets_it_up(self):
        for user, may in ((self.owen_user, False), (self.dana_user, True)):
            tablet = self.tablet.with_user(user)
            if may:
                tablet.action_use_this_device()
                with self.assertRaises(AccessError):  # not even managers can read the key
                    tablet.read(["key"])
            else:
                for button in (tablet.action_use_this_device, tablet.action_forget):
                    with self.assertRaises(AccessError):
                        button()

    def test_only_at_own_workplaces(self):
        """At a workplace of the company next door, the tablet would show who works there, and clock them in."""
        self.set_up()
        next_door = self.nursery.create({"name": "Next door", "point": "39.900, -98.579", "company_id": self.other.company_id.id})
        with self.assertRaises(AccessError):
            self.tablet.with_user(self.dana_user).place_id = next_door
        self.assertNotIn(self.other.name, [person["name"] for person in self.ask("people")["people"]])

    # ------------------------------------------------------------ in and out
    def test_names(self):
        """Everybody of this company. That somebody has a PIN, but not which."""
        self.hannah.pin = "2468"
        self.set_up()
        people = {person["name"]: person for person in self.ask("people")["people"]}
        self.assertEqual(list(people), ["Dana Whitlock", "Hannah Cole", "Omar Haddad", "Owen Pryce", "Theo Banks"])
        self.assertTrue(people["Hannah Cole"]["pin"] is True and people["Omar Haddad"]["pin"] is False)
        self.assertEqual(set(people["Omar Haddad"]), {"id", "name", "since", "pin", "picture"})
        picture = self.url_open(people["Omar Haddad"]["picture"])
        self.assertEqual(picture.status_code, 200)
        self.assertIn("private", picture.headers["Cache-Control"], "nobody else gets it from a cache on the way")

    def test_in_and_out(self):
        """Nobody is asked where they are. What the button said counts, however often it is pressed."""
        self.set_up()
        for _press in range(2):
            answer = self.ask("press", person=self.omar.id, want="in")
        self.assertTrue(answer["since"])
        hours = self.omar.attendance_ids
        self.assertEqual((len(hours), hours.in_mode, hours.in_words), (1, "kiosk", "Nursery, tablet"))
        for _press in range(2):
            answer = self.ask("press", person=self.omar.id, want="out")
        self.assertFalse(answer["since"])
        self.assertTrue(answer["until"])
        self.assertEqual((len(self.omar.attendance_ids), hours.out_words), (1, "Nursery, tablet"))
        self.assertIn("data", self.ask("press", person=self.other.id, want="in"))
        self.assertFalse(self.other.attendance_ids)

    def test_pin(self):
        self.hannah.pin = "2468"
        self.set_up()
        for pin in ("", "1111", None, False, "24680"):
            self.assertIn("wrong", self.ask("press", person=self.hannah.id, want="in", pin=pin))
        self.assertFalse(self.hannah.attendance_ids)
        self.assertTrue(self.ask("press", person=self.hannah.id, want="in", pin="2468")["since"])
        self.assertIn("wrong", self.ask("left", person=self.hannah.id, left="2026-03-02 22:00:00", pin="1"))
        self.company.attendance_kiosk_use_pin = True  # Odoo's setting: everybody needs one
        self.assertIn("don't have a PIN", self.ask("press", person=self.omar.id, want="in")["data"]["message"])
        self.assertFalse(self.omar.attendance_ids)

    def test_many_wrong_pins(self):
        """Nobody tries out all ten thousand. After five wrong ones this person waits, also with the right one, and nobody else does."""
        self.hannah.pin, self.omar.pin = "2468", "1357"
        self.set_up()
        with freeze_time("2026-03-02 15:00:10"):
            for _once in range(4):
                self.assertIn("isn't right", self.ask("press", person=self.hannah.id, want="in", pin="1111")["wrong"])
            self.assertIn("at 9:02", self.ask("left", person=self.hannah.id, left="2026-03-02 14:00:00", pin="1111")["wrong"], "by the clock on that wall")
            self.assertIn("Too many", self.ask("press", person=self.hannah.id, want="in", pin="2468")["wrong"])
            self.assertTrue(self.ask("press", person=self.omar.id, want="in", pin="1357")["since"])
        counted = self.env["clock.tablet.wrong"].search([("employee_id", "=", self.hannah.id)])
        self.assertEqual((counted.wrong, counted.tablet_id), (5, self.tablet), "while somebody waits, nothing is counted")
        with freeze_time("2026-03-02 15:01:11"):
            self.assertIn("at 9:04", self.ask("press", person=self.hannah.id, want="in", pin="1111")["wrong"], "one more, and it's two minutes")
        with freeze_time("2026-03-02 15:03:12"):
            self.assertTrue(self.ask("press", person=self.hannah.id, want="in", pin="2468")["since"])
        self.assertFalse(counted.exists(), "the right one, and it starts from the beginning")

    def test_wrong_pins_wait_longer(self):
        """A quarter of an hour at most. After half a day without a wrong one, it starts again."""
        tries, now = self.env["clock.tablet.wrong"], fields.Datetime.to_datetime("2026-03-02 15:00:00")
        waits = []
        for _once in range(12):
            with freeze_time(now):
                until = tries._try(self.tablet, self.hannah, False)
                waits.append(round((until - now).total_seconds() / 60) if until else 0)
                now = max(until or now, now) + timedelta(seconds=1)
        self.assertEqual(waits, [0, 0, 0, 0, 1, 2, 4, 8, 15, 15, 15, 15])
        with freeze_time(now + timedelta(hours=13)):
            self.assertFalse(tries._try(self.tablet, self.hannah, False))
            self.assertEqual(tries.search([("employee_id", "=", self.hannah.id)]).wrong, 1)

    def test_let_them_in(self):
        """A manager does that on the page of the tablet, and nobody else."""
        for _once in range(5):
            self.env["clock.tablet.wrong"]._try(self.tablet, self.hannah, False)
        counted = self.tablet.with_user(self.dana_user).wrong_ids
        self.assertTrue(counted.waits)
        with self.assertRaises(AccessError):
            counted.with_user(self.owen_user).action_let_in()
        with self.assertRaises(AccessError):
            counted.wrong = 0
        counted.action_let_in()
        self.assertFalse(self.env["clock.tablet.wrong"]._try(self.tablet, self.hannah, True))

    # ------------------------------------------------------------ hours of the day
    def today(self, now, *hours, person=None):
        """What "Goodbye" says for somebody who came and left at these times."""
        person = person or self.omar
        for came, left in hours:
            with freeze_time(came):
                self.press({}, person, clock_at=self.nursery)
            with freeze_time(left):
                self.press({}, person, clock_at=self.nursery)
        with freeze_time(now):
            return person._clock_today(self.nursery)

    def test_dinner_time(self):
        """7 PM in Chicago is already tomorrow for a company on UTC, which every new Odoo is. The whole day still counts."""
        self.assertEqual((self.omar.tz or "UTC", self.nursery.tz), ("UTC", CHICAGO))
        answer = self.today("2026-03-03 01:00:00", ("2026-03-02 14:00:00", "2026-03-02 18:00:00"), ("2026-03-02 21:30:00", "2026-03-03 01:00:00"))
        self.assertEqual(answer, {"minutes": 450, "until": "2026-03-03 01:00:00"})
        self.assertEqual(self.today("2026-03-03 07:00:00")["minutes"], 0, "and at 1 AM a new day has begun")

    def test_long_day(self):
        """Odoo cuts ten hours into eight and two. On the tablet it is one day, with the time they really left."""
        answer = self.today("2026-03-02 23:00:00", ("2026-03-02 13:00:00", "2026-03-02 23:00:00"))
        self.assertEqual((len(self.omar.attendance_ids), answer), (2, {"minutes": 600, "until": "2026-03-02 23:00:00"}))

    def test_night(self):
        """10 PM to 7 AM counts for the day on which it ends, also if Odoo cut it."""
        self.assertEqual(self.today("2026-03-03 13:00:00", ("2026-03-03 04:00:00", "2026-03-03 13:00:00"))["minutes"], 540)
        self.assertEqual(self.today("2026-03-04 08:00:00", ("2026-03-03 21:00:00", "2026-03-04 08:00:00"), person=self.hannah)["minutes"], 660)

    def test_what_does_not_count(self):
        """What a manager refused, and what a colleague did, even if somebody pointed the hours of one at those of the other."""
        self.assertEqual(self.today("2026-03-02 23:00:00", ("2026-03-02 13:00:00", "2026-03-02 23:00:00"))["minutes"], 600)
        self.today("2026-03-02 23:00:00", ("2026-03-02 14:00:00", "2026-03-02 15:00:00"), person=self.hannah)
        self.hannah.attendance_ids.source_attendance_id = self.omar.attendance_ids.sorted("check_in")[:1]
        for person, minutes in ((self.omar, 600), (self.hannah, 60)):
            self.assertEqual(self.today("2026-03-02 23:00:00", person=person)["minutes"], minutes)
        self.omar.attendance_ids.sorted("check_in")[:1].action_refuse()
        self.assertEqual(self.today("2026-03-02 23:00:00"), {"minutes": 0, "until": False})

    # ------------------------------------------------------------ forgot to clock out
    def test_forgot(self):
        self.set_up()
        self.ask("press", person=self.omar.id, want="in")
        hours = self.omar.attendance_ids
        came = hours.check_in - timedelta(days=1)
        hours.check_in = came
        answer = self.ask("left", person=self.omar.id, left=str(came + timedelta(hours=8)))
        self.assertEqual((answer["since"], answer["manager"]), (False, "Dana"))
        self.assertEqual((hours.state, hours.said, hours.out_words), ("draft", True, "Said by them"))
        self.assertIn("data", self.ask("left", person=self.other.id, left=str(came)))

    def test_what_the_manager_said(self):
        """Somebody without a login never sees a message. The tablet tells them, the next time they are here."""
        self.set_up()
        with freeze_time("2026-03-03 15:00:00"):
            self.omar._clock_say("2026-03-02 15:00:00", "2026-03-02 23:30:00", "")
            said = self.omar.attendance_ids
            self.assertEqual(self.ask("press", person=self.omar.id, want="in")["news"], [], "nobody has answered yet")
            said.with_user(self.dana_user).action_validate()
        with freeze_time("2026-03-03 23:00:00"):
            for _once in range(2):  # the first answer may get lost on the way
                news = self.ask("press", person=self.omar.id, want="out")["news"]
                self.assertEqual([(one["yes"], one["who"], plain(one["when"])) for one in news], [(True, "Dana", "Mon, Mar 2, 9:00 AM – 5:30 PM")], "with the overtime")
        with freeze_time("2026-03-04 15:00:00"):
            self.assertEqual(self.ask("press", person=self.omar.id, want="in")["news"], [])
            said.with_user(self.dana_user).action_refuse()
            self.assertEqual([one["yes"] for one in self.ask("press", person=self.omar.id, want="in")["news"]], [False], "the last answer counts")
