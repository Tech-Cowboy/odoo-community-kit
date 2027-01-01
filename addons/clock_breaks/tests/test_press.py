from datetime import timedelta

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, tagged

from .common import BreakCase, at


@tagged("post_install", "-at_install")
class TestPress(BreakCase):

    def test_a_break_is_not_hung_on_a_person_in_another_company(self):
        """A manager can't move a running short break onto somebody in a company that isn't theirs: it would block that person's button."""
        other = self.env["res.company"].create({"name": "Another Yard"})
        them = self.env["hr.employee"].create({"name": "Far Away", "company_id": other.id, "contract_date_start": "2026-01-01"})
        rest = self.env["clock.rest"].create({"employee_id": self.owen.id, "start": at("12:00")})
        dana = rest.with_user(self.dana_user).with_context(allowed_company_ids=self.company.ids)
        with self.assertRaises(AccessError):
            dana.write({"employee_id": them.id})
        self.assertEqual(rest.employee_id, self.owen, "it stayed with Owen")

    def test_a_finished_break_cannot_be_set_running_again(self):
        """Clearing the end of a finished short break would set it running and block the person's “I'm back”. It is refused."""
        rest = self.env["clock.rest"].create({"employee_id": self.owen.id, "start": at("12:00"), "stop": at("12:10")})
        with self.assertRaisesRegex(UserError, "running again"):
            rest.write({"stop": False})

    def test_an_approver_hangs_no_break_on_somebody_else(self):
        """Lena looks after Theo only. His running break can't become Owen's, where it would block the button."""
        self.theo.attendance_manager_id = self.lena_user
        rest = self.env["clock.rest"].create({"employee_id": self.theo.id, "start": at("12:00")})
        with self.assertRaises(AccessError):
            rest.with_user(self.lena_user).with_context(allowed_company_ids=self.company.ids).write({"employee_id": self.owen.id, "attendance_id": False})

    def test_one_short_break_after_the_other(self):
        """The first one is still running from yesterday, because somebody typed in the end of the work by hand."""
        self.env["clock.rest"].create({"employee_id": self.owen.id, "start": at("12:00", "2026-10-13")})
        self.tap("08:00", "in")
        self.tap("10:00", "rest")
        self.assertEqual(self.env["clock.rest"].search_count([("employee_id", "=", self.owen.id), ("stop", "=", False)]), 1)

    def test_a_day_with_a_meal_break(self):
        self.tap("08:00", "in")
        self.tap("12:00", "meal")
        self.assertEqual(self.owen.attendance_state, "checked_out", "off the clock")
        with self.clock("12:10"):
            on = self.owen._breaks_now()[self.owen.id]
            self.assertEqual((on["kind"], on["since"], on["minutes"]), ("meal", at("12:00"), 30))
            self.assertEqual(self.owen._break_state()["on"]["since"], "2026-10-14 17:00:00")
        self.tap("12:31", "back")
        self.tap("16:31", "out")
        self.assertEqual(self.hours(), [("08:00", "12:00", True), ("12:31", "16:31", False)])
        self.assertEqual(self.worked(), timedelta(hours=8), "the break is not in it, and Odoo has nothing to take off a second time")
        self.assertFalse(self.Hours.search([("employee_id", "=", self.owen.id), ("break_duration", "!=", 0)]))
        with self.clock("16:40"):
            self.assertFalse(self.owen._breaks_now(), "gone home, not on a break")

    def test_a_short_break_changes_no_hours(self):
        self.tap("08:00", "in")
        self.tap("10:00", "rest")
        self.assertEqual(self.owen.attendance_state, "checked_in")
        with self.clock("10:05"):
            self.assertEqual(self.owen._breaks_now()[self.owen.id]["kind"], "rest")
        self.tap("10:12", "back")
        self.tap("12:00", "out")
        self.assertEqual(self.hours(), [("08:00", "12:00", False)])
        self.assertEqual(self.worked(), timedelta(hours=4))
        self.assertEqual(self.env["clock.rest"].search([("employee_id", "=", self.owen.id)]).minutes, 12)

    def test_an_old_page(self):
        """What the button said and what is true are two things. Nothing here clocks anybody in or out by mistake."""
        with self.assertRaisesRegex(UserError, "not clocked in"):
            self.tap("07:00", "meal")
        with self.assertRaisesRegex(UserError, "not clocked in"):
            self.tap("07:00", "rest")
        with self.assertRaisesRegex(UserError, "clocked out"):
            self.tap("07:00", "back")
        self.assertFalse(self.hours())
        self.tap("08:00", "in")
        self.tap("09:00", "back")
        self.assertEqual(self.hours(), [("08:00", False, False)], "was never away, and still isn't")
        self.tap("12:00", "meal")
        self.tap("12:01", "meal")
        self.assertEqual(self.hours(), [("08:00", "12:00", True)], "the second tap changes nothing")
        with self.assertRaisesRegex(UserError, "not clocked in"):
            self.tap("12:02", "rest")
        self.tap("12:30", "back")
        self.tap("12:31", "back")
        self.assertEqual(self.hours(), [("08:00", "12:00", True), ("12:30", False, False)])
        self.tap("16:00", "out")
        with self.assertRaisesRegex(UserError, "not clocked in"):
            self.tap("16:01", "meal")

    def test_one_break_into_the_other(self):
        self.tap("08:00", "in")
        self.tap("11:50", "rest")
        self.tap("12:00", "meal")
        rest = self.env["clock.rest"].search([("employee_id", "=", self.owen.id)])
        self.assertEqual((rest.stop, rest.minutes), (at("12:00"), 10))
        self.assertEqual(self.hours(), [("08:00", "12:00", True)])

    def test_leaving_from_a_break(self):
        self.tap("08:00", "in")
        self.tap("12:00", "meal")
        self.tap("12:20", "home")
        with self.clock("12:21"):
            self.assertFalse(self.owen._breaks_now())
        self.assertEqual(self.hours(), [("08:00", "12:00", False)])
        self.tap("13:00", "in")
        self.tap("13:10", "rest")
        self.tap("14:00", "out")
        self.assertEqual(self.env["clock.rest"].search([("employee_id", "=", self.owen.id)]).stop, at("14:00"), "a short break ends with the work")
        with self.clock("14:01"):
            self.assertFalse(self.owen._breaks_now())

    def test_not_coming_back_on_an_old_page(self):
        """The menu was still open, and Owen is back at work, from the tablet. It must not say that his work ended with the break."""
        self.tap("08:00", "in")
        self.tap("12:00", "meal")
        self.tap("12:30", "back")
        with self.assertRaisesRegex(UserError, "clock is running"):
            self.tap("12:31", "home")
        self.assertEqual(self.hours(), [("08:00", "12:00", True), ("12:30", False, False)])
        self.tap("16:00", "out")
        with self.assertRaisesRegex(UserError, "clocked out already"):
            self.tap("16:01", "home")
        self.assertEqual(self.hours(), [("08:00", "12:00", True), ("12:30", "16:00", False)])

    def test_nobody_is_on_a_break_for_ever(self):
        self.tap("08:00", "in")
        self.tap("12:00", "meal")
        with self.clock("15:59"):
            self.assertTrue(self.owen._breaks_now())
        with self.clock("16:00"):
            self.assertFalse(self.owen._breaks_now(), "gone home")
        self.tap("17:00", "back")
        self.assertEqual(self.owen.attendance_state, "checked_in", "the page still said so, and here they are")

    def test_over_midnight(self):
        self.tap("20:00", "in")
        self.tap("23:50", "meal")
        with self.clock("00:10", "2026-10-15"):
            self.assertTrue(self.owen._breaks_now())
        self.tap("00:20", "back", day="2026-10-15")
        self.tap("04:20", "out", day="2026-10-15")
        self.assertEqual(self.worked(), timedelta(hours=7, minutes=50))

    def test_odoos_overtime(self):
        """Owen works ten hours with a break, and Lena ten hours in one go. Odoo has to find the same overtime for both."""
        rules, work = self.env["hr.time.rule"], self.company.attendance_work_entry_type_id
        extra = rules.search([], limit=1).work_entry_type_id
        rules.search([]).active = False
        rules.create({"name": "More than eight hours", "working_hours_mode": "day", "expected_hours": 8, "condition_work_entry_type_ids": work.ids, "work_entry_type_id": extra.id})
        for clock, want in (("08:00", "in"), ("17:00", "meal"), ("17:30", "back"), ("18:30", "out")):
            self.tap(clock, want)
            if want == "meal":
                self.assertEqual(self.hours(), [("08:00", "16:00", True), ("16:00", "17:00", False)], "nine hours before the break: Odoo cuts them in two")
                with self.clock("17:10"):
                    self.assertEqual(self.owen._breaks_now()[self.owen.id]["since"], at("17:00"), "and still, Owen is on a break since five")
        self.tap("08:00", "in", self.lena)
        self.tap("17:15", "rest", self.lena)
        self.tap("18:00", "out", self.lena)
        self.assertEqual(self.env["clock.rest"].search([("employee_id", "=", self.lena.id)]).minutes, 45, "until she left, not until Odoo's cut at four")
        for who in (self.owen, self.lena):
            self.assertEqual((self.worked(who), who.total_overtime), (timedelta(hours=10), 2), who.name)

    def test_odoo_clocks_out_by_itself(self):
        """Owen forgot to clock out, and his short break is still running. Odoo ends his day two hours after the plan of eight. The meal break
        doesn't bring that any closer, because it isn't work."""
        self.company.write({"auto_check_out": True, "auto_check_out_mode": "tolerance", "auto_check_out_tolerance": 2})
        for clock, want in (("08:00", "in"), ("12:00", "meal"), ("12:30", "back"), ("15:00", "rest")):
            self.tap(clock, want)
        for clock, state in (("18:20", "checked_in"), ("20:00", "checked_out")):
            with self.clock(clock):
                self.Hours._cron_auto_check_out()
            self.owen.invalidate_recordset()
            self.assertEqual(self.owen.attendance_state, state, clock)
        self.assertAlmostEqual(self.worked() / timedelta(hours=1), 10, 2)
        self.assertEqual(self.hours()[0], ("08:00", "12:00", True))
        self.assertEqual((self.hours()[-1][1:], self.env["clock.rest"].search([("employee_id", "=", self.owen.id)]).stop), (("18:30", False), at("18:30")), "it ends with the work")

    def test_a_day_close_to_the_plan(self):
        """Odoo can agree by itself when a day is close to the plan. Two halves are no reason to ask a manager."""
        self.company.write({"attendance_validation": "tolerance_validation", "attendance_validation_tolerance": 0.5})
        self.tap("08:00", "in")
        self.tap("12:00", "meal")
        self.tap("12:30", "back")
        self.assertEqual(self.Hours.search([("employee_id", "=", self.owen.id)]).mapped("state"), ["draft", "draft"])
        self.tap("16:40", "out")
        self.assertEqual(set(self.Hours.search([("employee_id", "=", self.owen.id)]).mapped("state")), {"validated"})
        self.tap("08:00", "in", self.lena)
        self.tap("12:00", "meal", self.lena)
        self.tap("12:30", "back", self.lena)
        self.tap("14:00", "out", self.lena)
        self.assertEqual(self.Hours.search([("employee_id", "=", self.lena.id)]).mapped("state"), ["draft", "draft"], "too short for the plan")

    def test_only_what_is_switched_on(self):
        self.company.break_rest = False
        self.assertEqual(self.owen._break_kinds(), ["meal"])
        self.tap("08:00", "in")
        with self.assertRaisesRegex(UserError, "isn't there any more"):
            self.tap("09:00", "rest")
        self.company.write({"break_rest": True, "single_check_in": True})
        if not self.owen.version_id._is_flexible():
            self.assertEqual(self.owen._break_kinds(), ["rest"], "with Odoo's Single Check-In nobody can clock out by hand")

    def test_a_break_never_counts_twice(self):
        with self.assertRaisesRegex(ValidationError, "count twice"):
            self.company.write({"break_meal": True, "attendance_break_management": True})
        self.env.user.group_ids += self.env.ref("base.group_system")
        with Form(self.env["res.config.settings"]) as settings:
            self.assertTrue(settings.break_meal)
            settings.attendance_break_management = True
            self.assertFalse(settings.break_meal, "one or the other")
        settings.record.execute()
        self.assertEqual((self.company.break_meal, self.company.attendance_break_management), (False, True))
        with Form(self.env["res.config.settings"]) as settings:
            settings.break_meal = True
        settings.record.execute()
        self.assertEqual((self.company.break_meal, self.company.attendance_break_management), (True, False))
        with self.assertRaisesRegex(ValidationError, "from 1 to 240"):
            self.company.break_meal_minutes = 0

    def test_a_program_that_only_knows_odoo(self):
        """It switches on Odoo's own breaks and knows nothing of ours. That is as good as choosing them in the settings, and no mistake."""
        self.company.attendance_break_management = True
        self.assertFalse(self.company.break_meal)
        with self.assertRaisesRegex(ValidationError, "count twice"):
            self.company.break_meal = True
        self.assertFalse(self.env["res.company"].create({"name": "Another Yard", "attendance_break_management": True}).break_meal)
        self.assertTrue(self.env["res.company"].create({"name": "One More"}).break_meal)

    def test_installed_next_to_odoos_own_breaks(self):
        from odoo.addons.clock_breaks import keep_odoos_breaks
        self.company.write({"break_meal": False, "attendance_break_management": True})
        self.env.cr.execute("UPDATE res_company SET break_meal = true WHERE id = %s", [self.company.id])
        self.company.invalidate_recordset()
        keep_odoos_breaks(self.env)
        self.assertEqual((self.company.break_meal, self.company.attendance_break_management), (False, True))

    def test_what_others_may_see(self):
        self.tap("08:00", "in")
        self.tap("09:00", "rest")
        self.assertTrue(self.env["clock.rest"].with_user(self.owen_user).search([]))
        self.assertFalse(self.env["clock.rest"].with_user(self.lena_user).search([]))
        self.assertTrue(self.env["clock.rest"].with_user(self.dana_user).search([]))
        with self.assertRaises(AccessError):
            self.env["clock.rest"].with_user(self.owen_user).search([]).stop = at("09:30")

    def test_a_short_break_that_somebody_forgot_to_end(self):
        """It ends with the work, and a manager puts in the right time."""
        self.tap("08:00", "in")
        self.tap("10:00", "rest")
        entry = self.tap("16:00", "out")
        rest = entry.rest_ids
        self.assertEqual((rest.minutes, entry.worked_hours), (360, 8))
        self.assertFalse(entry.message_ids.filtered(lambda note: "short break" in note.body), "the button leaves no note")
        with Form(entry.with_user(self.dana_user)) as form, form.rest_ids.edit(0) as line:
            line.stop = at("10:12")
        self.assertEqual((rest.minutes, entry.worked_hours), (12, 8), "the hours stay as they are")
        [note] = entry.message_ids.filtered(lambda note: "short break" in note.body)
        self.assertRegex(note.body, "Dana Whitlock: a short break was 10:00.*4:00.*10:00.*10:12")
        rest.with_user(self.dana_user).unlink()
        self.assertTrue(entry.message_ids.filtered(lambda note: "Dana Whitlock: deleted a short break" in note.body))

    def test_a_short_break_lies_within_the_work(self):
        """A manager can change its times, in the form or over the API, but not to something that can't have been."""
        self.tap("08:00", "in")
        self.tap("10:00", "rest")
        self.tap("10:10", "back")
        rest = self.owen.last_attendance_id.rest_ids.with_user(self.dana_user)
        with self.clock("14:00"):
            for values in ({"stop": at("10:10", "2027-06-01")}, {"stop": at("14:10")}, {"start": at("07:30")}, {"start": at("10:00", "2026-10-13")}):
                with self.assertRaisesRegex(ValidationError, "within the hours"), self.env.cr.savepoint():
                    rest.write(values)
            rest.write({"start": at("08:00"), "stop": at("08:15")})
        self.tap("16:00", "out")
        with self.clock("20:00"):
            with self.assertRaisesRegex(ValidationError, "within the hours"), self.env.cr.savepoint():
                rest.stop = at("17:00")
            rest.stop = at("16:00")
        self.assertEqual(rest.minutes, 480)

    def test_a_short_break_stays_with_its_person(self):
        """Lena looks after Theo. That gives her nothing to say about the hours of Owen."""
        self.tap("08:00", "in")
        entry = self.tap("16:00", "out")
        self.tap("08:00", "in", self.theo)
        self.tap("10:00", "rest", self.theo)
        self.theo.attendance_manager_id = self.lena_user
        mine = self.env["clock.rest"].with_user(self.lena_user)
        with self.assertRaises((AccessError, ValidationError)):
            mine.create({"employee_id": self.theo.id, "attendance_id": entry.id, "start": at("09:00"), "stop": at("11:00")})
        with self.assertRaises((AccessError, ValidationError)):
            mine.search([]).attendance_id = entry.id
