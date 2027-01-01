from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import freeze_time, new_test_user, tagged

from .common import AT_WORK, ClockCase

NOW = "2026-03-03 15:00:00"  # a Tuesday, 9 AM in Chicago


@tagged("post_install", "-at_install")
@freeze_time(NOW)
class TestHours(ClockCase):

    def say(self, came, left=False, note="My phone was empty", user=None):
        self.env["hr.attendance"].with_user(user or self.owen_user).clock_say(came, left, note)
        self.env.invalidate_all()
        return self.env["hr.attendance"].search([("employee_id.user_id", "=", (user or self.owen_user).id)], order="check_in desc", limit=1)

    # ------------------------------------------------------------ hours come from the clock
    def test_nobody_types_in_their_own_hours(self):
        """Every new user has Odoo's right to do so."""
        Hours, day = self.env["hr.attendance"].with_user(self.owen_user), {"check_in": "2026-03-02 14:00:00", "check_out": "2026-03-02 22:00:00"}
        with self.assertRaisesRegex(UserError, "Forgot the clock"):
            Hours.create({**day, "employee_id": self.owen.id})
        with self.assertRaises(UserError):
            Hours.with_context(clock_check=False, skip_time_rules=True).create(day)
        # Somebody who works in two companies: the clock of this one counts, also when the other one is open and the name comes from a default.
        other = self.env["res.company"].create({"name": "Another Nursery"})
        self.owen_user.company_ids += other
        self.env["hr.employee"].create({"name": "Owen Pryce", "user_id": self.owen_user.id, "company_id": other.id})
        with self.assertRaises(UserError):
            Hours.with_context(allowed_company_ids=[other.id, self.company.id], default_employee_id=self.owen.id).create(day)
        hours = self.press(AT_WORK).with_user(self.owen_user)
        self.assertFalse(hours.can_edit)
        # Every field there is, also what another app may add one day, and what looks calculated: Odoo lets people write "worked_hours".
        for name in hours._fields.keys() - self.env["mail.thread"]._fields.keys():
            with self.assertRaises(UserError, msg=name):
                hours.write({name: 9.5 if hours._fields[name].type == "float" else False})

    def test_messages_are_free(self):
        hours = self.press(AT_WORK).with_user(self.owen_user)
        hours.message_post(body="My phone says 200 feet, but I was at the gate")
        hours.message_subscribe(self.owen_user.partner_id.ids)
        hours.write({"message_follower_ids": []})
        self.assertIn(self.owen_user.partner_id, hours.message_partner_ids)

    def test_managers_do(self):
        for user in (self.dana_user, self.env.user):
            hours = self.env["hr.attendance"].with_user(user).create({"employee_id": self.owen.id, "check_in": "2026-03-02 14:00:00", "check_out": "2026-03-02 20:00:00"})
            self.assertEqual(hours.in_words, "Typed in")
            hours.check_out = "2026-03-02 19:00:00"
            self.assertTrue(hours.can_edit)
            hours.sudo().unlink()

    def test_the_driver_does(self):
        """And the list says that it was typed in. That it was the clock, or where, can't be made up."""
        self.owen.clock_anywhere = True
        Hours, day = self.env["hr.attendance"].with_user(self.owen_user), {"employee_id": self.owen.id, "check_in": "2026-03-02 14:00:00", "check_out": "2026-03-02 20:00:00"}
        clocked = self.press({}).id
        for claim in ({"in_mode": "systray"}, {"in_where": "here"}, {"out_meters": 20}, {"said": True}, {"source_attendance_id": clocked}):
            with self.assertRaisesRegex(UserError, "Only the clock", msg=str(claim)):
                Hours.create({**day, **claim})
            with self.assertRaisesRegex(UserError, "Only the clock", msg=str(claim)):
                Hours.with_context(**{f"default_{name}": value for name, value in claim.items()}).create(day)
        hours = Hours.create(day)
        hours.check_out = "2026-03-02 19:00:00"
        with self.assertRaisesRegex(UserError, "Only the clock"):
            hours.write({"in_mode": "systray", "in_where": "here"})
        self.assertEqual(hours.in_words, "Typed in")

    def test_their_break_is_theirs(self):
        """Odoo's "Break Management": people write down their own break, also after a long day, when Odoo works out the overtime again."""
        self.company.attendance_break_management = True
        with freeze_time("2026-03-02 13:00:00"):
            self.press(AT_WORK)
        with freeze_time("2026-03-02 23:30:00"):
            self.press(AT_WORK)
        hours = self.owen.attendance_ids.sorted("check_in")[0].with_user(self.owen_user)
        self.assertTrue(hours.can_edit)
        hours.break_duration = 0.5
        self.assertEqual(hours.break_duration, 0.5)

    def test_overtime_says_the_same(self):
        """Odoo cuts a long day in two. Nobody typed in the second part."""
        with freeze_time("2026-03-02 13:00:00"):
            self.press(AT_WORK)
        with freeze_time("2026-03-02 23:30:00"):
            self.press(AT_WORK)
        self.assertEqual(self.owen.attendance_ids.mapped("in_words"), ["Nursery, 70 feet"] * 2)

    def test_cut_twice(self):
        """One hour of the day counts more, and the week was too long: Odoo cuts off the rest of the day, and then a part of that rest."""
        rules, work = self.env["hr.time.rule"], self.company.attendance_work_entry_type_id
        extra = rules.search([], limit=1).work_entry_type_id
        rules.search([]).active = False
        rules.create([{"name": mode, "working_hours_mode": mode, "expected_hours": hours, "timing_start": start, "timing_stop": stop,
                       "condition_work_entry_type_ids": work.ids, "work_entry_type_id": extra.id} for mode, hours, start, stop in (("day", 0, 20, 21), ("week", 4, 0, 24))])
        for moment in ("2026-03-02 17:00:00", "2026-03-02 23:00:00"):
            with freeze_time(moment):
                self.press(AT_WORK)
        with freeze_time("2026-03-09 08:00:00"):
            rules.env["hr.attendance"]._cron_process_week_time_rules()
        parts = self.owen.attendance_ids
        self.assertTrue(parts.source_attendance_id.source_attendance_id, "a part of a part")
        self.assertEqual(set(parts.mapped("in_words")), {"Nursery, 70 feet"})

    def test_parts_that_are_none(self):
        """Hours that point at themselves, in a circle, or at a colleague's: a wrong import, or a manager who tries things out."""
        with freeze_time("2026-03-02 14:00:00"):
            colleague = self.press(AT_WORK)
        one, two = self.env["hr.attendance"].create([{"employee_id": self.theo.id, "check_in": f"2026-03-02 {hour}:00:00", "check_out": f"2026-03-02 {hour}:30:00"} for hour in (14, 15)])
        for first, second in ((one, two), (two, one), (colleague, two)):
            one.source_attendance_id, two.source_attendance_id = first, second
            self.env.invalidate_all()
            self.assertEqual((one | two).with_user(self.dana_user).mapped("in_words"), ["Typed in", "Typed in"])
            self.assertFalse(colleague & one._cut_off())
            self.assertNotIn(one, colleague._cut_off())

    # ------------------------------------------------------------ forgot the clock
    def test_forgot_to_clock_out(self):
        with freeze_time("2026-03-02 14:00:00"):
            hours = self.press(AT_WORK)
        self.assertEqual(self.say("2026-03-02 14:00:00", "2026-03-02 22:05:00", "Ran for the bus"), hours)
        self.assertEqual((hours.state, hours.said, hours.said_note), ("draft", True, "Ran for the bus"))
        self.assertEqual((hours.in_words, hours.out_words), ("Nursery, 70 feet", "Said by them"))
        message = hours.message_ids[0]
        self.assertIn("came Mon, Mar 2, 8:00 AM, left Mon, Mar 2, 4:05 PM", message.body)
        self.assertEqual(message.partner_ids, self.dana_user.partner_id)
        with self.assertRaises((UserError, AccessError)):
            hours.with_user(self.owen_user).action_validate()
        self.press(AT_WORK)
        self.assertEqual(self.owen.attendance_state, "checked_in", "today goes on as always")
        hours.with_user(self.dana_user).action_validate()
        self.assertEqual(hours.state, "validated")

    def test_the_approver_agrees(self):
        """No other right than being somebody's approver. Odoo gives that person a small right by itself."""
        lead = new_test_user(self.env, "lena", "base.group_user", name="Lena Marsh", company_id=self.company.id)
        self.owen.attendance_manager_id = lead
        hours = self.say("2026-03-02 14:00:00", "2026-03-02 22:00:00")
        self.assertEqual(hours.message_ids[0].partner_ids, lead.partner_id)
        mine = self.env["hr.attendance"].with_user(lead).search([("said", "=", True)])
        self.assertEqual((mine, mine.in_words), (hours, "Said by them"))
        mine.action_validate()
        self.assertEqual(hours.state, "validated")
        self.theo.attendance_ids.create({"employee_id": self.theo.id, "check_in": "2026-03-02 14:00:00", "check_out": "2026-03-02 22:00:00", "state": "draft"})
        self.assertFalse(self.env["hr.attendance"].with_user(lead).search([("employee_id", "=", self.theo.id)]), "not her people")

    def test_without_an_approver(self):
        """Odoo leaves the approver empty. Then it's no use to tell a manager who may not even look at these hours."""
        lead = new_test_user(self.env, "alex", "base.group_user", name="Alex Juniper", company_id=self.company.id)
        next_door = self.env["res.company"].create({"name": "Next door"})
        away = new_test_user(self.env, "bea", "base.group_user,hr_attendance.group_hr_attendance_manager", name="Bea Cedar", company_id=next_door.id, company_ids=next_door.ids)
        boss = self.env["hr.employee"].create({"name": "Alex Juniper", "user_id": lead.id, **self.hired})
        self.owen.write({"attendance_manager_id": False, "parent_id": boss.id})
        people = self.say("2026-03-02 14:00:00", "2026-03-02 22:00:00").message_ids[0].partner_ids
        self.assertIn(self.dana_user.partner_id, people)
        self.assertFalse(people & (lead | away).partner_id)
        lead.group_ids += self.env.ref("hr_attendance.group_hr_attendance_user")
        self.assertEqual(self.owen._who_agrees(), lead, "with the right, one's own manager is enough")

    def test_where_to_find_it(self):
        """Odoo hides its menu "Management" from those who are only the approver of some people."""
        lead = new_test_user(self.env, "lena", "base.group_user", name="Lena Marsh", company_id=self.company.id)
        self.owen.attendance_manager_id = lead
        for user, names in ((self.owen_user, set()), (lead, {"menu_said_approver"}), (self.dana_user, {"menu_said"})):
            menus = self.env["ir.ui.menu"].with_user(user).load_menus(False).values()
            self.assertEqual({menu["xmlid"].split(".")[1] for menu in menus if menu.get("xmlid", "").startswith("clock_in_place.menu_said")}, names, user.name)

    def test_forgot_to_clock_in(self):
        """At work since eight, noticed at nine."""
        hours = self.press(AT_WORK)
        self.assertEqual(self.say("2026-03-03 14:00:00"), hours)
        self.assertEqual((hours.check_in, hours.check_out), (fields.Datetime.to_datetime("2026-03-03 14:00:00"), False))
        self.assertEqual(hours.in_words, "Said by them")
        self.assertEqual(self.owen.attendance_state, "checked_in")

    def test_a_whole_day(self):
        self.press(AT_WORK)
        hours = self.say("2026-03-02 14:00:00", "2026-03-02 22:00:00")
        self.assertEqual(len(self.owen.attendance_ids), 2, "today still runs")
        said = self.owen.attendance_ids.filtered("said")
        self.assertEqual((said.state, said.in_words, said.out_words), ("draft", "Said by them", "Said by them"))
        self.assertFalse(hours.said)

    def told(self, hours):
        """How often a manager heard about these hours."""
        return len(hours.message_ids.filtered(lambda message: "forgot the clock" in message.body))

    def test_say_it_again(self):
        """As long as nobody agreed. The last word counts, and the manager hears it once more."""
        hours = self.say("2026-03-02 14:00:00", "2026-03-02 22:00:00")
        self.assertEqual(self.say("2026-03-02 14:00:00", "2026-03-02 22:00:00"), hours)
        self.assertEqual(self.told(hours), 1, "sent twice, because the answer got lost")
        self.assertEqual(self.say("2026-03-02 15:00:00", "2026-03-02 21:30:00", "It was nine, not eight"), hours)
        self.assertEqual((hours.worked_hours, hours.said_note, hours.state, self.told(hours)), (6.5, "It was nine, not eight", "draft", 2))
        hours.with_user(self.dana_user).action_refuse()
        self.assertEqual(self.say("2026-03-02 15:00:00", "2026-03-02 21:30:00", "Ask Theo, we left together"), hours)
        self.assertEqual((hours.state, self.told(hours), len(self.owen.attendance_ids)), ("draft", 3, 1))
        self.say("2026-03-02 22:00:00", "2026-03-02 23:00:00")
        self.assertEqual(len(self.owen.attendance_ids), 2, "another part of the day is another entry")

    def test_what_a_manager_agreed_to_stays(self):
        hours = self.say("2026-03-02 14:00:00", "2026-03-02 22:00:00")
        hours.with_user(self.dana_user).action_validate()
        with self.assertRaises(ValidationError):
            self.say("2026-03-02 13:00:00", "2026-03-02 22:00:00")
        with freeze_time("2026-03-01 14:00:00"):
            self.press(AT_WORK)
        with freeze_time("2026-03-01 20:00:00"):
            self.press(AT_WORK)
        with self.assertRaises(ValidationError):  # and so does what the clock knows
            self.say("2026-03-01 13:00:00", "2026-03-01 21:00:00")

    def test_a_real_start_survives_a_refusal(self):
        """Clocked in at 20 seconds past eight, forgot to clock out, and said a wrong time. The page knows no seconds."""
        with freeze_time("2026-03-02 14:00:20"):
            hours = self.press(AT_WORK)
        self.say("2026-03-02 14:00:20", "2026-03-02 23:30:00")
        hours.with_user(self.dana_user).action_refuse()
        self.assertEqual(self.say("2026-03-02 14:00:00", "2026-03-02 22:00:00"), hours)
        self.assertEqual((hours.in_words, hours.out_words, hours.check_in.second), ("Nursery, 70 feet", "Said by them", 20))

    def test_agreed_and_then_refused(self):
        """Odoo cuts the overtime off when a manager agrees. That part is still there when the same day is said again."""
        hours = self.say("2026-03-02 13:00:00", "2026-03-02 23:30:00")
        hours.with_user(self.dana_user).action_validate()
        self.assertTrue(hours.overtime_attendance_ids)
        hours.with_user(self.dana_user).action_refuse()
        self.assertEqual(self.owen.attendance_ids.mapped("state"), ["refused", "refused"], "also where Odoo forgets the overtime")
        self.say("2026-03-02 13:00:00", "2026-03-02 23:00:00")
        self.assertEqual((self.owen.attendance_ids, hours.worked_hours), (hours, 10))

    def test_waits_for_a_person(self):
        """Also where Odoo validates by itself what is close to the plan."""
        self.company.write({"attendance_validation": "tolerance_validation", "attendance_validation_tolerance": 12})
        self.assertEqual(self.say("2026-03-02 14:00:00", "2026-03-02 22:00:00").state, "draft")

    def test_what_cannot_be(self):
        for came, left, text in (
            ("2026-03-02 14:00:00", False, "when you came and when you left"),
            (False, False, "when you came"),
            ("2026-03-02 14:00:00", "2026-03-02 13:00:00", "after the start"),
            ("2026-03-03 14:00:00", "2026-03-03 22:00:00", "still to come"),
            ("2026-03-01 14:00:00", "2026-03-02 14:00:00", "more than 16 hours"),
            ("2026-01-05 14:00:00", "2026-01-05 22:00:00", "a month ago"),
        ):
            with self.assertRaisesRegex(UserError, text):
                self.say(came, left)
        self.press(AT_WORK)
        with self.assertRaisesRegex(UserError, "has already"):
            self.say(str(fields.Datetime.now()))

    def test_without_an_employee(self):
        self.owen.user_id = False
        with self.assertRaisesRegex(UserError, "isn't linked"):
            self.say("2026-03-02 14:00:00", "2026-03-02 22:00:00")

    def test_past_midnight(self):
        hours = self.say("2026-03-02 02:00:00", "2026-03-02 09:00:00")
        self.assertEqual(hours.check_out - hours.check_in, timedelta(hours=7))

    # ------------------------------------------------------------ what the manager answered
    def test_they_hear_the_answer(self):
        """Once for each answer, with the times as they are on the clock at work, and nothing for what a manager said about themselves."""
        said = self.say("2026-03-02 13:00:00", "2026-03-02 23:30:00")
        before = said.message_ids
        said.with_user(self.dana_user).action_validate()
        message = said.message_ids - before
        self.assertEqual((message.author_id, message.notified_partner_ids), (self.dana_user.partner_id, self.owen_user.partner_id))
        self.assertIn("Dana Whitlock agreed: Mon, Mar 2, 7:00 AM – 5:30 PM counts.", message.body.replace("\u202f", " "), "with the overtime")
        before = said.message_ids
        said.with_user(self.dana_user).action_validate()
        self.assertEqual(said.message_ids, before, "pressed twice")
        said.with_user(self.dana_user).action_refuse()
        self.assertIn("didn't agree", (said.message_ids - before).body)
        hers = self.say("2026-03-02 13:00:00", "2026-03-02 20:00:00", user=self.dana_user)
        before = hers.message_ids
        hers.with_user(self.dana_user).action_validate()
        self.assertEqual(hers.message_ids, before)

    def test_only_what_was_said(self):
        """Whoever validates a whole month of hours from the clock doesn't send a message for each day."""
        with freeze_time("2026-03-02 14:00:00"):
            self.press(AT_WORK)
        with freeze_time("2026-03-02 20:00:00"):
            hours = self.press(AT_WORK)
        before = hours.message_ids
        hours.with_user(self.dana_user).action_validate()
        self.assertEqual((hours.message_ids, hours.said_by_id.id), (before, False))
