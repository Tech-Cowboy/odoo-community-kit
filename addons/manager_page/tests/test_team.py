from datetime import date, datetime, timedelta

from freezegun import freeze_time

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import PAGE, ManagerCase

NOW = "2026-06-10 15:00:00"  # a Wednesday, ten in the morning in Chicago


@tagged("post_install", "-at_install")
class TestTimeOff(ManagerCase):
    def setUp(self):
        super().setUp()
        self.needs("hr.leave")
        self.startClassPatcher(freeze_time(NOW))
        self.people = {who: self.employee(who, leave_manager_id=self.users["dana"].id) for who in ("dana", "owen", "lena")}
        self.kind = self.env["hr.work.entry.type"].create({
            "name": "Vacation", "code": "TESTVAC", "count_as": "absence", "requires_allocation": False, "leave_validation_type": "hr",
            "request_unit": "day"})

    def ask(self, who, first, last=None, why="A wedding", **more):
        """Asked for with the rights of an ordinary person at work."""
        self.users[who].group_ids += self.env.ref("hr_holidays.group_hr_holidays_employee")
        leave = self.env["hr.leave"].with_user(self.users[who]).create({
            "employee_id": self.people[who].id, "work_entry_type_id": self.kind.id, "name": why,
            "request_date_from": first, "request_date_to": last or first, **more})
        return leave.sudo()

    def test_yes_and_undo(self):
        leave = self.ask("lena", date(2026, 6, 15), date(2026, 6, 17))
        row = self.row("dana", "time_off", leave)
        self.assertEqual((row["title"], row["quote"]), ("Lena Test", "A wedding"))
        self.assertIn("Vacation, 3 days: ", row["text"])
        answer = self.press("dana", "time_off", leave, "approve", seen=row["seen"])
        self.assertEqual((leave.state, self.part("dana", "time_off")["count"]), ("validate", 0))
        self.assertIn("accepted", self.told(self.users["lena"], leave)[-1], "Odoo's own message, from Odoo's own button")
        self.undo("dana", "time_off", leave, "approve", answer)
        self.assertEqual((leave.state, self.part("dana", "time_off")["count"]), ("confirm", 1))
        self.assertIn("isn't approved yet", self.told(self.users["lena"], leave)[-1], "They were told yes, so they are told this too")

    def test_no_with_a_reason(self):
        leave = self.ask("lena", date(2026, 6, 15))
        self.assertIn("Vacation, 1 day: ", self.row("dana", "time_off", leave)["text"], "Not 1 days")
        answer = self.press("dana", "time_off", leave, "decline", "  Two others are off <b>then</b>  ")
        self.assertEqual(leave.state, "refuse")
        self.assertNotIn("undo", answer, "The message is out")
        self.assertIn("Two others are off &lt;b&gt;then&lt;/b&gt;", self.told(self.users["lena"], leave)[-1])

    def test_who_else_is_off(self):
        other = self.ask("owen", date(2026, 6, 16), date(2026, 6, 18))
        self.press("dana", "time_off", other, "approve")
        self.assertIn("Owen Test is off too", self.row("dana", "time_off", self.ask("lena", date(2026, 6, 15), date(2026, 6, 17)))["chips"])
        self.assertFalse(self.row("dana", "time_off", self.ask("lena", date(2026, 6, 22)))["chips"])
        helpers = self.env["hr.employee"].create([{"name": f"Helper {number}", "tz": "America/Chicago"} for number in range(3)])
        self.env["hr.leave"].create([{  # whoever may approve it doesn't have to ask, so these are approved at once
            "employee_id": one.id, "work_entry_type_id": self.kind.id, "request_date_from": date(2026, 6, 25), "request_date_to": date(2026, 6, 25)}
            for one in helpers])
        chips = self.row("dana", "time_off", self.ask("lena", date(2026, 6, 25)))["chips"]
        self.assertEqual(chips, ["Helper 0 is off too", "Helper 1 is off too", "and 1 more"])

    def test_the_same_ones_as_odoo_shows(self):
        """Odoo's own filter leaves out what somebody asked for themselves, unless HR has to say yes to everything."""
        self.kind.leave_validation_type = "manager"
        self.ask("dana", date(2026, 6, 15))
        self.assertEqual(self.part("dana", "time_off")["count"], 0)

    def test_somebody_who_only_approves_for_their_own_people(self):
        """No rights in HR, only named as the approver of Lena. They get hers and nobody else's, and can't take a yes back."""
        self.kind.leave_validation_type = "manager"
        self.people["lena"].leave_manager_id = self.join("kim", PAGE)
        hers, his = self.ask("lena", date(2026, 6, 15)), self.ask("owen", date(2026, 6, 15))
        self.assertEqual([row["id"] for row in self.part("kim", "time_off")["rows"]], [hers.id])
        answer = self.press("kim", "time_off", hers, "approve")
        self.assertEqual(hers.state, "validate")
        self.assertNotIn("undo", answer)
        self.assertIn("isn't there any more", self.press("kim", "time_off", his, "approve")["say"])
        self.assertEqual(his.state, "confirm")

    def test_two_have_to_say_yes(self):
        self.kind.leave_validation_type = "both"
        self.people["lena"].leave_manager_id = self.join("kim", PAGE)
        leave = self.ask("lena", date(2026, 6, 15))
        self.assertIn("has to approve it as well", self.press("kim", "time_off", leave, "approve")["say"])
        self.assertEqual((leave.state, self.part("kim", "time_off")["count"], self.part("dana", "time_off")["count"]), ("validate1", 0, 1))
        answer = self.press("dana", "time_off", leave, "approve")
        self.assertEqual(leave.state, "validate")
        self.assertNotIn("undo", answer, "Odoo would take back the first yes as well, and that one was Kim's")

    def test_the_day(self):
        self.press("dana", "time_off", self.ask("lena", date(2026, 6, 9), date(2026, 6, 11)), "approve")
        self.assertIsNone(self.by("owen").show()["off"], "Without any right in Time Off there is nothing about it, and nothing breaks")
        self.users["owen"].group_ids += self.env.ref("hr_holidays.group_hr_holidays_employee")
        page = self.by("owen").show()
        self.assertIn(("Lena Test", "until tomorrow"), [(one["name"], one["text"]) for one in page["off"]["people"]])
        self.assertEqual([any("Lena" in thing["text"] for thing in day["things"]) for day in page["week"]], [True, True, False, False, False, False, False])
        self.assertNotIn("wedding", str(page), "Who is off may be known to everybody, but not why")

    def test_two_with_the_same_first_name(self):
        """Both are named, and whoever is away for some hours only is named with them."""
        self.kind.request_unit = "half_day"
        self.people["owen"].name = "Lena Marsh"
        self.press("dana", "time_off", self.ask("lena", date(2026, 6, 11)), "approve")
        self.press("dana", "time_off", self.ask("owen", date(2026, 6, 11), request_date_from_period="am", request_date_to_period="am"), "approve")
        self.press("dana", "time_off", self.ask("owen", date(2026, 6, 12)), "approve")
        week = [[thing["text"] for thing in day["things"] if "Lena" in thing["text"]] for day in self.by("dana").show()["week"]]
        self.assertEqual(week[1:3], [["Lena Test, Lena Marsh (0.5 days) off"], ["Lena off"]])


@tagged("post_install", "-at_install")
class TestClocks(ManagerCase):
    def setUp(self):
        super().setUp()
        self.needs("hr.attendance")
        self.startClassPatcher(freeze_time(NOW))
        self.lena, self.owen = self.employee("lena"), self.employee("owen")
        self.clock = self.env["hr.attendance"].create({"employee_id": self.lena.id, "check_in": datetime(2026, 6, 9, 13, 2)})  # 8:02 yesterday

    def test_a_forgotten_clock_out(self):
        today = self.env["hr.attendance"].create({"employee_id": self.owen.id, "check_in": datetime(2026, 6, 10, 12)})
        row = self.row("dana", "clocks", self.clock)
        self.assertEqual(row["text"].replace("\N{NARROW NO-BREAK SPACE}", " "), "Clocked in yesterday at 8:02 AM, and never out")
        button = row["buttons"][0]
        self.assertEqual((button["from"], button["to"], button["value"]), ("2026-06-09T08:03", "2026-06-10T10:00", "2026-06-09T16:02"))
        self.assertEqual(self.part("dana", "clocks")["count"], 1, "Whoever came today is just at work")
        self.assertEqual([one["name"] for one in self.by("dana").show()["working"]["people"]], ["Owen Test"])
        answer = self.press("dana", "clocks", self.clock, "out", "2026-06-09T17:15")
        self.assertEqual(self.clock.check_out, datetime(2026, 6, 9, 22, 15))
        self.undo("dana", "clocks", self.clock, "out", answer)
        self.assertFalse(self.clock.check_out)
        self.assertFalse(today.check_out)

    def test_somebody_who_works_at_night(self):
        """Owen came at ten in the evening. At two he is at work and has forgotten nothing. At noon he should have been home for long."""
        self.clock.check_out = datetime(2026, 6, 9, 21)
        night = self.env["hr.attendance"].create({"employee_id": self.owen.id, "check_in": datetime(2026, 6, 10, 3)})
        for now, waits in (("2026-06-10 07:00:00", False), ("2026-06-10 17:00:00", True)):
            with self.subTest(now), freeze_time(now):
                self.assertEqual([row["id"] for row in self.part("dana", "clocks")["rows"]], night.ids if waits else [])
                self.assertEqual([one["name"] for one in self.by("dana").show()["working"]["people"]], [] if waits else ["Owen Test"])

    def test_many_at_work(self):
        """A dozen faces are enough. The number counts all of them."""
        people = self.env["hr.employee"].create([{"name": f"Helper {number}"} for number in range(15)])
        self.env["hr.attendance"].create([{"employee_id": one.id, "check_in": datetime(2026, 6, 10, 12)} for one in people])
        working = self.by("dana").show()["working"]
        self.assertEqual((working["count"], len(working["people"])), (15, 12))

    def test_no_time_that_cant_be(self):
        for wrong in ("2026-06-09T08:00", "2026-06-10T11:00", "2026-06-11T09:00", ""):
            with self.assertRaises(UserError):
                self.press("dana", "clocks", self.clock, "out", wrong)

    def test_no_undo_when_they_have_clocked_in_again(self):
        answer = self.press("dana", "clocks", self.clock, "out", "2026-06-09T17:15")
        self.env["hr.attendance"].create({"employee_id": self.lena.id, "check_in": datetime(2026, 6, 10, 14)})
        with self.assertRaises(UserError):
            self.undo("dana", "clocks", self.clock, "out", answer)

    def test_not_without_the_right(self):
        self.assertEqual(self.part("owen", "clocks")["count"], 0)
        self.assertIsNone(self.by("owen").show()["working"])
        with self.assertRaises(UserError):
            self.press("owen", "clocks", self.clock, "out", "2026-06-09T17:15")
        with self.assertRaises(AccessError):
            self.press("lena", "clocks", self.clock, "out", "2026-06-09T17:15")


@tagged("post_install", "-at_install")
class TestShifts(ManagerCase):
    def setUp(self):
        super().setUp()
        self.needs("week.schedule")
        self.startClassPatcher(freeze_time(NOW))
        self.lena, self.owen = self.employee("lena"), self.employee("owen")
        self.shift = self.shifts.create({"name": "Register", "start": datetime(2026, 6, 12, 14), "stop": datetime(2026, 6, 12, 22), "needed": 1})

    def test_put_somebody_on_it(self):
        self.shifts.create({
            "name": "Watering", "start": datetime(2026, 6, 12, 12), "stop": datetime(2026, 6, 12, 18), "employee_ids": [(6, 0, self.owen.ids)]})
        self.assertEqual([row["title"] for row in self.part("dana", "shifts")["rows"]], ["Register"])
        people = {person["name"]: person for person in self.by("dana").people("manager.part.shifts", self.shift.id)["people"]}
        self.assertTrue(people["Owen Test"]["off"])
        self.assertFalse(people["Lena Test"]["off"])
        answer = self.press("dana", "shifts", self.shift, "put", self.lena.id)
        self.assertEqual((self.shift.employee_ids, self.part("dana", "shifts")["count"]), (self.lena, 0))
        self.undo("dana", "shifts", self.shift, "put", answer)
        self.assertEqual((self.shift.employee_ids, self.part("dana", "shifts")["count"]), (self.env["hr.employee"], 1))

    def test_somebody_who_isnt_free(self):
        """The manager may know better. So it works, but the window asks once more, and the answer says what the schedule would say."""
        self.shifts.create({
            "name": "Watering", "start": datetime(2026, 6, 12, 12), "stop": datetime(2026, 6, 12, 18), "employee_ids": [(6, 0, self.owen.ids)]})
        people = self.by("dana").people("manager.part.shifts", self.shift.id)["people"]
        self.assertEqual({person["name"]: person["sure"] for person in people if person["id"] in (self.lena | self.owen).ids}, {"Lena Test": False, "Owen Test": True})
        self.assertNotIn("check", self.press("dana", "shifts", self.shift, "put", self.lena.id)["say"])
        self.shift.employee_ids = False
        said = self.press("dana", "shifts", self.shift, "put", self.owen.id)["say"]
        self.assertTrue(said.startswith("Owen Test does it: Register, Friday. Please check: Owen Test already has Watering, "), said)
        self.assertEqual(self.shift.employee_ids, self.owen)

    def test_a_shift_stays_in_its_company(self):
        """Two companies are open. The schedule moves an empty shift to wherever the person works, so only people of its own company are offered."""
        if "company_id" not in self.shift._fields:
            self.skipTest("These shifts are all of one company")
        other, ours = self.env["res.company"].create({"name": "The Second Nursery"}), self.env.company
        self.users["dana"].company_ids += other
        far = self.env["hr.employee"].create({"name": "Far Away", "company_id": other.id})
        for companies in (ours + other, other + ours):
            self.companies = companies
            self.assertNotIn(far.id, [person["id"] for person in self.by("dana").people("manager.part.shifts", self.shift.id)["people"]])
            with self.assertRaisesRegex(UserError, "choose again"):
                self.press("dana", "shifts", self.shift, "put", far.id)
            answer = self.press("dana", "shifts", self.shift, "put", self.lena.id)
            self.assertEqual((self.shift.company_id, self.shift.employee_ids), (ours, self.lena))
            self.undo("dana", "shifts", self.shift, "put", answer)
            self.assertEqual((self.shift.company_id, self.shift.employee_ids), (ours, self.env["hr.employee"]))
            self.assertEqual(self.part("dana", "shifts")["count"], 1)

    def test_two_are_needed(self):
        self.shift.needed = 2
        answer = self.press("dana", "shifts", self.shift, "put", self.lena.id)
        self.assertFalse(answer["gone"], "One is still missing, so it still waits")
        self.assertIn("1 of 2 are missing", self.row("dana", "shifts", self.shift)["chips"])

    def test_not_what_is_over_or_far_away(self):
        for start in (datetime(2026, 6, 9, 14), datetime(2026, 8, 1, 14)):
            self.shifts.create({"name": "Other", "start": start, "stop": start + timedelta(hours=4)})
        self.assertEqual(self.part("dana", "shifts")["count"], 1)
        self.assertEqual(self.part("owen", "shifts")["count"], 0, "Only whoever plans the week")

    def test_the_end_of_the_shift_is_filled_in(self):
        self.needs("hr.attendance")
        self.shifts.create({
            "name": "Register", "start": datetime(2026, 6, 9, 13), "stop": datetime(2026, 6, 9, 21, 30), "employee_ids": [(6, 0, self.lena.ids)]})
        clock = self.env["hr.attendance"].create({"employee_id": self.lena.id, "check_in": datetime(2026, 6, 9, 13, 2)})
        self.assertEqual(self.row("dana", "clocks", clock)["buttons"][0]["value"], "2026-06-09T16:30")
