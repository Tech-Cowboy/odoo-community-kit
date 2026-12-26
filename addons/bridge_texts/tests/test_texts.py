from datetime import datetime, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.modules.neutralize import get_neutralization_queries
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.bridge_base.tests.company import check_companies
from odoo.addons.bridge_texts.models.words import number, parts, plain, pretty
from odoo.addons.staff_bridge.models.enterprise import EnterpriseError


class Enterprise:
    """A stand-in for Enterprise: just enough of its API, without a network. No text can leave from here."""

    def __init__(self):
        self.texts, self.stop, self.last, self.down, self.lose_answer = {}, {}, 100, False, False

    def __call__(self, _self, model, method, **values):
        if self.down:
            raise EnterpriseError("Enterprise said 401: the API key is wrong or has expired")
        if model == "sms.sms" and method == "create":
            new = values["vals_list"][0]
            assert new["uuid"] not in [row["uuid"] for row in self.texts.values()], "Sent twice"
            self.last += 1
            self.texts[self.last] = {"id": self.last, "state": "outgoing", "failure_type": False, **new}
            if self.lose_answer:
                self.lose_answer = False
                raise EnterpriseError("Enterprise did not answer (Timeout). Check the address.")
            return [self.last]
        rows = self.texts if model == "sms.sms" else {key: {"id": key, "number": value} for key, value in self.stop.items()}
        tests = {"=": lambda a, b: a == b, "in": lambda a, b: a in b}
        found = [row for row in rows.values() if all(tests[how](row[name], value) for name, how, value in values["domain"])]
        return [row["id"] for row in found] if method == "search" else found


class TextCase(TransactionCase):

    def setUp(self):
        super().setUp()
        self.there = ask = Enterprise()
        self.startPatcher(patch.object(self.registry["staff.bridge.enterprise"], "_ask", lambda *args, **values: ask(*args, **values)))
        self.settings = self.env["ir.config_parameter"].sudo()
        self.settings.set_bool("bridge_texts.live", True)
        self.settings.set_int("bridge_texts.from", 8)
        self.settings.set_int("bridge_texts.to", 20)
        self.env.company.write({"name": "Juniper Lane Nursery", "tz": "America/Chicago"})
        self.texts, self.jobs = self.env["staff.text"], self.env["staff.bridge.job"]
        self.jobs.search([]).unlink()
        self.owen, self.lena = self.env["hr.employee"].create([{"name": "Owen", "work_phone": "(555) 555-0102"}, {"name": "Lena"}])
        self.owen.sudo().text_number = "+15555550102"
        self.clock(datetime(2027, 1, 5, 18))  # noon in Chicago

    def clock(self, now):
        """Fields.Datetime.now is what our code asks for the time."""
        if hasattr(self, "_clock"):
            self._clock.stop()
        self._clock = patch.object(fields.Datetime, "now", lambda *args: now)
        self._clock.start()
        self.addCleanup(patch.stopall)
        self.now = now

    def run_queue(self):
        for job in self.jobs.search([("state", "=", "waiting"), ("next_try", "<=", self.now)], order="id"):
            job._run()


@tagged("post_install", "-at_install")
class TestTexts(TextCase):

    def test_words(self):
        self.assertEqual(plain("“Can’t” wait – 5 € …\n Łukasz, José ß 🌱"), "\"Can't\" wait - 5 EUR ... Lukasz, Jose ss")
        self.assertEqual([parts("x" * size) for size in (1, 160, 161, 306, 307)], [1, 1, 2, 2, 3])
        for words, wanted in (("(555) 555-0101", "+15555550101"), ("1 555 555 0101", "+15555550101"), ("+44 20 7946 0000", "+442079460000"),
                              ("555-0101", None), ("", None), ("+12", None), ("(155) 555-0101", None)):
            self.assertEqual(number(words), wanted, words)

        self.assertEqual((pretty("+15555550101"), pretty("+442079460000"), pretty(False)), ("(555) 555-0101", "+442079460000", ""))

    def test_only_number_and_words_go_there(self):
        text = self.texts._tell(self.owen, "Please come at nine")
        self.run_queue()
        [row] = self.there.texts.values()
        self.assertEqual((row["number"], row["body"], row["state"]), ("+15555550102", "Juniper Lane Nursery: Please come at nine", "outgoing"))
        self.assertEqual(set(row), {"id", "state", "failure_type", "number", "body", "uuid", "sms_type"})
        self.assertEqual(text.state, "handed")
        self.assertTrue(text.action_open_there()["url"].endswith(f"/odoo/sms.sms/{row['id']}"))
        for theirs, ours in (("pending", "sent"), ("sent", "delivered")):
            row["state"] = theirs
            self.jobs._add_work("in", "text", row["id"])
            self.run_queue()
            self.assertEqual(text.state, ours)

    def test_practice_cannot_go_out(self):
        self.settings.set_bool("bridge_texts.live", False)
        text = self.texts._tell(self.owen, "Hello")
        self.run_queue()
        [row] = self.there.texts.values()
        self.assertEqual((row["state"], row["to_delete"], text.state), ("canceled", True, "practice"))
        self.jobs._add_work("in", "text", row["id"])
        self.run_queue()
        self.assertEqual((text.state, self.texts._bridge_compare()), ("practice", 0))

    def test_practice_is_the_default(self):
        self.settings.search([("key", "=", "bridge_texts.live")]).unlink()
        self.texts._tell(self.owen, "Hello")
        self.run_queue()
        self.assertEqual([row["state"] for row in self.there.texts.values()], ["canceled"])

    def test_practice_stays_practice(self):
        """Written at night to try it out, and in the morning somebody has switched on real texts."""
        self.clock(datetime(2027, 1, 6, 5))  # eleven at night in Chicago
        self.settings.set_bool("bridge_texts.live", False)
        tried = self.texts._tell(self.owen, "Only a try")
        self.settings.set_bool("bridge_texts.live", True)
        real = self.texts._tell(self.owen, "The van leaves at nine")
        self.clock(datetime(2027, 1, 6, 15))
        self.run_queue()
        self.assertEqual([row["state"] for row in self.there.texts.values()], ["canceled", "outgoing"])
        self.assertEqual((tried.state, real.state), ("practice", "handed"))

    def test_real_texts_can_be_stopped_while_they_wait(self):
        self.clock(datetime(2027, 1, 6, 5))
        text = self.texts._tell(self.owen, "The van leaves at nine")
        self.settings.set_bool("bridge_texts.live", False)
        self.clock(datetime(2027, 1, 6, 15))
        self.run_queue()
        self.assertEqual((text.state, [row["state"] for row in self.there.texts.values()]), ("practice", ["canceled"]))

    def test_a_neutralized_copy_only_practices(self):
        self.env.flush_all()
        for query in get_neutralization_queries(["bridge_texts"]):  # what Odoo runs in a copy
            self.env.cr.execute(query)
        self.env.cr.execute("SELECT key FROM ir_config_parameter WHERE key LIKE 'bridge_texts.%' ORDER BY key")
        self.assertEqual(self.env.cr.fetchall(), [("bridge_texts.from",), ("bridge_texts.to",)])  # no "live", and that is practice

    def test_another_company_sees_nothing(self):
        check_companies(self, self.texts._tell(self.owen, "Hello"))
        boss = self.env["res.users"].search([("login", "=", "boss_other")])
        with self.assertRaises(AccessError):  # nor do they write any: this company would pay for them
            self.env["staff.text.compose"].with_user(boss).create({"words": "Hello", "employee_ids": []})

    def test_why_not(self):
        text = self.texts._tell(self.owen, "Hello")
        self.run_queue()
        [row] = self.there.texts.values()
        for code, words in (("sms_credit", "No credit"), ("sms_acc", "isn't set up"), ("sms_number_format", "can't get texts"), ("something_new", "something_new")):
            row.update(state="error", failure_type=code)
            self.jobs._add_work("in", "text", row["id"])
            self.run_queue()
            self.assertEqual(text.state, "failed")
            self.assertIn(words, text.why)

    def test_no_yes_no_text(self):
        text = self.texts._tell(self.lena, "Hello")
        self.assertEqual((text.state, text.why), ("dropped", "Has not said yes to texts."))
        self.run_queue()
        self.assertFalse(self.there.texts)

    def test_only_the_person_says_yes(self):
        boss = new_test_user(self.env, "texts_boss", groups="hr.group_hr_manager")
        with self.assertRaises(UserError):
            self.lena.with_user(boss).text_number = "+15555550103"
        with self.assertRaises(UserError):
            self.env["hr.employee"].with_user(boss).create({"name": "New", "text_number": "+15555550104"})
        user = new_test_user(self.env, "texts_lena", groups="base.group_user")
        self.lena.user_id = user
        with self.assertRaises(AccessError):
            self.texts.with_user(user).search([])
        mine = self.env["staff.text.mine"].with_user(user).create({"number": "12"})
        with self.assertRaises(UserError):
            mine.action_yes()
        mine.number = "(555) 555-0103"
        mine.action_yes()
        self.assertEqual(self.lena.text_number, "+15555550103")
        self.run_queue()
        self.assertIn("You said yes", [*self.there.texts.values()][0]["body"])
        self.texts._tell(self.lena, "Hello")
        mine.action_no()
        self.assertFalse(self.lena.text_number)
        self.run_queue()
        self.assertEqual(len(self.there.texts), 1, "The one that was waiting stays here")
        self.assertEqual(self.texts.search([("employee_id", "=", self.lena.id)], limit=1).why, "They turned texts off.")

    def test_a_no_while_it_waits(self):
        text = self.texts._tell(self.owen, "Hello")
        self.owen.sudo().text_number = "+15555550109"  # past our own bookkeeping
        self.run_queue()
        self.assertEqual((text.state, len(self.there.texts)), ("dropped", 0))

    def test_stop_list(self):
        self.there.stop[7] = "+15555550102"
        text = self.texts._tell(self.owen, "Hello")
        self.run_queue()  # nobody told us, so we look before each text
        self.assertEqual((text.state, len(self.there.texts), self.owen.text_number), ("dropped", 0, False))
        self.owen.sudo().text_number = "+15555550102"
        self.assertEqual(self.texts._bridge_compare(), 1)
        self.run_queue()
        self.assertFalse(self.owen.text_number)
        user = new_test_user(self.env, "texts_owen", groups="base.group_user")
        self.owen.user_id = user
        with self.assertRaises(UserError):
            self.env["staff.text.mine"].with_user(user).create({"number": "(555) 555-0102"}).action_yes()

    def test_stop_webhook(self):
        self.assertEqual(self.jobs._hook_kinds()["phone.blacklist"], "text_stop")
        self.there.stop[8] = "+15555550102"
        self.jobs._add_work("in", "text_stop", 8)
        self.run_queue()
        self.assertFalse(self.owen.text_number)

    def test_quiet_hours(self):
        for now, wanted in (
            (datetime(2027, 1, 6, 3), datetime(2027, 1, 6, 14)),  # 9 in the evening: next morning at 8
            (datetime(2027, 1, 6, 11), datetime(2027, 1, 6, 14)),  # 5 in the morning: the same one
            (datetime(2027, 1, 6, 14), datetime(2027, 1, 6, 14)),
            (datetime(2027, 3, 14, 4), datetime(2027, 3, 14, 13)),  # the night the clocks change
        ):
            self.clock(now)
            self.assertEqual(self.texts._tell(self.owen, "Hello").at, wanted)
        self.clock(datetime(2027, 1, 6, 3))
        self.assertEqual(self.texts._tell(self.owen, "Hello").why, "Quiet hours. It goes out Wed, Jan 6, 8:00 AM.")
        self.assertEqual(self.texts._tell(self.owen, "Hello", urgent=True).at, self.now)
        self.assertEqual(self.texts._tell(self.owen, "Hello", start=datetime(2027, 1, 6, 13)).at, self.now, "At seven it starts, so eight is too late")
        self.assertEqual(self.texts._tell(self.owen, "Hello", start=self.now - timedelta(hours=1)).state, "dropped")

    def test_a_company_on_utc(self):
        self.env.company.tz = "UTC"
        self.env.user.tz = "America/Chicago"
        self.clock(datetime(2027, 1, 6, 11))
        self.assertEqual(self.texts._tell(self.owen, "Hello").at, datetime(2027, 1, 6, 14))
        self.env.ref("base.user_admin").tz = "America/Chicago"
        self.env.user.tz = False  # the queue runs as a user without one
        self.assertEqual(self.texts._tell(self.owen, "Hello").at, datetime(2027, 1, 6, 14))

    def test_enterprise_is_away(self):
        self.there.down = True
        text = self.texts._tell(self.owen, "Hello")
        self.run_queue()
        self.assertEqual(text.state, "waiting")
        self.assertIn("API key", text.why)
        self.there.down = False
        self.clock(self.now + timedelta(hours=1))
        self.run_queue()
        self.assertEqual((text.state, text.why), ("handed", False))

    def test_too_late_and_night(self):
        self.there.down = True
        late, soon = self.texts._tell(self.owen, "Hello"), self.texts._tell(self.owen, "Hello again", urgent=True)
        self.run_queue()
        self.there.down = False
        self.clock(datetime(2027, 1, 6, 2, 30))  # half past eight in the evening, still not too late
        late.until = soon.until = datetime(2027, 1, 6, 4)
        self.run_queue()
        self.assertEqual((late.state, late.at, soon.state), ("waiting", datetime(2027, 1, 6, 14), "handed"))
        self.clock(datetime(2027, 1, 6, 23))
        self.run_queue()
        self.assertEqual((late.state, late.why), ("failed", "It could not go out in time."))

    def test_lost_answer_sends_once(self):
        self.there.lose_answer = True
        text = self.texts._tell(self.owen, "Hello")
        self.run_queue()
        self.assertEqual(text.state, "waiting")
        self.clock(self.now + timedelta(minutes=5))
        self.run_queue()
        self.assertEqual((text.state, len(self.there.texts)), ("handed", 1))

    def test_missed_webhook(self):
        text = self.texts._tell(self.owen, "Hello")
        self.run_queue()
        [row] = self.there.texts.values()
        row["state"] = "sent"
        self.assertEqual(self.texts._bridge_compare(), 1)
        self.run_queue()
        self.assertEqual((text.state, self.texts._bridge_compare()), ("delivered", 0))

    def test_writing_one(self):
        boss = new_test_user(self.env, "texts_boss", groups="hr.group_hr_user", tz="America/Chicago")
        compose = self.env["staff.text.compose"].with_user(boss)
        text = compose.create({"employee_ids": [(6, 0, (self.owen | self.lena).ids)], "words": "Come at nine 🌱"})
        self.assertEqual((text.preview, text.without), ("Juniper Lane Nursery: Come at nine", "Lena has not said yes to texts."))
        self.assertFalse(compose.new({}).without)
        text.action_send()
        self.assertEqual(self.texts.search([], limit=2).mapped("state"), ["dropped", "waiting"])
        with self.assertRaises(UserError):
            compose.create({"employee_ids": [(6, 0, self.owen.ids)], "words": "x" * 290}).action_send()
        with self.assertRaises(UserError):
            compose.create({"employee_ids": [(6, 0, self.owen.ids)], "words": "🌱"}).action_send()
        long = self.texts._tell(self.owen, "x" * 400)
        self.assertEqual(len(long.body), 300)
        waiting = self.texts.with_user(boss).search([("state", "=", "waiting")])
        with self.assertRaises(AccessError):
            waiting.write({"bridge_sms": 7})  # which text it is over there, only the bridge says
        waiting.action_cancel()
        self.run_queue()
        self.assertFalse(self.there.texts)
        staff = new_test_user(self.env, "texts_staff", groups="base.group_user")
        with self.assertRaises(AccessError):
            compose.with_user(staff).create({"words": "Hello"})

    def test_settings(self):
        with self.assertRaises(ValidationError):
            self.env["res.config.settings"].create({"texts_from": 20, "texts_to": 8})
        self.assertEqual(self.env["res.config.settings"].create({}).texts_from, 8)
