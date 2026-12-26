from datetime import UTC, date, datetime, time, timedelta
from urllib.parse import unquote
from zoneinfo import ZoneInfo

from freezegun import freeze_time
from psycopg2 import IntegrityError

from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger

ZONE = "America/Chicago"
FIRST, LAST = date(2026, 3, 2), date(2026, 3, 15)  # two weeks from a Monday on. On the 8th the clocks go one hour forward


@tagged("post_install", "-at_install")
@freeze_time("2026-03-20 15:00:00")
class TestPaySheets(HttpCase):
    """The company stays on UTC, like in every new Odoo, while the business is in Chicago."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create({"name": "Juniper Lane Nursery", "tz": "UTC", "pay_rule": "week", "pay_week_start": "1"})
        rights = {"company_id": cls.company.id, "company_ids": [(6, 0, cls.company.ids)], "tz": ZONE}
        cls.manager = new_test_user(cls.env, "dana.pay", groups="base.group_user,pay_sheets.group_pay_manager", **rights)
        cls.colleague = new_test_user(cls.env, "owen.pay", groups="base.group_user", **rights)
        cls.env = cls.env(user=cls.manager, context={"allowed_company_ids": cls.company.ids, "tz": ZONE})
        hired = {"company_id": cls.company.id, "tz": ZONE, "date_version": date(2026, 1, 5), "contract_date_start": date(2026, 1, 5)}
        cls.owen, cls.theo = (cls.env["hr.employee"].sudo().create({"name": name, **hired}) for name in ("Owen Pryce", "Theo Banks"))

    def moment(self, day, clock):
        return datetime.combine(date(2026, 3, day), time.fromisoformat(clock), ZoneInfo(ZONE)).astimezone(UTC).replace(tzinfo=None)

    def clock(self, who, day, start, stop, until=None, **values):
        """At work on this day of March, by the clock on the wall in Chicago."""
        return self.env["hr.attendance"].create({
            "employee_id": who.id, "check_in": self.moment(day, start), "check_out": stop and self.moment(until or day, stop), **values})

    def sheet(self, first=FIRST, last=LAST):
        return self.env["pay.sheet"].create({"first": first, "last": last})

    def hours(self, sheet, who):
        """[regular, overtime, double time, time off]"""
        return [round(minutes / 60, 2) for minutes in sheet.line_ids.filtered(lambda one: one.employee_id == who)._minutes()]

    def kinds(self, sheet):
        return [issue["kind"] for issue in sheet.issues or []]

    def leave(self, who, first, last, state="validate", **values):
        kind = self.env["hr.work.entry.type"].sudo().search([("requires_allocation", "=", False), ("count_as", "=", "absence")], limit=1)
        leave = self.env["hr.leave"].sudo().create({
            "employee_id": who.id, "work_entry_type_id": kind.id, "request_date_from": date(2026, 3, first), "request_date_to": date(2026, 3, last), **values})
        leave.write({"state": state})
        return leave

    # ------------------------------------------------------------ counting
    def test_days_are_days_in_chicago(self):
        self.clock(self.owen, 2, "17:00", "23:30")  # in UTC the next day already
        self.clock(self.owen, 7, "22:00", "06:00", until=8)  # the night in which an hour is missing
        sheet = self.sheet()
        self.assertEqual(sheet.tz, ZONE)
        self.assertEqual({day: parts[0] for day, parts in sheet.line_ids.days.items()}, {"2026-03-02": 390, "2026-03-07": 7 * 60})

    def test_overtime_counts_the_whole_week(self):
        """Pay period from Wednesday to Tuesday: Monday and Tuesday count for the overtime, but they are paid on the sheet before."""
        for day in range(2, 7):
            self.clock(self.owen, day, "08:00", "17:00")
        sheet = self.sheet(date(2026, 3, 4), date(2026, 3, 10))
        self.assertEqual(self.hours(sheet, self.owen), [22, 5, 0, 0])
        self.assertEqual(self.hours(self.sheet(date(2026, 2, 25), date(2026, 3, 3)), self.owen), [18, 0, 0, 0])

    def test_workweek_begins_on_the_chosen_day(self):
        for day in range(4, 10):
            self.clock(self.owen, day, "08:00", "16:00")
        self.assertEqual(self.hours(self.sheet(), self.owen), [48, 0, 0, 0], "Two weeks: Wednesday to Sunday, and Monday")
        self.company.pay_week_start = "3"
        self.env["pay.sheet"].search([]).action_refresh()
        self.assertEqual(self.hours(self.env["pay.sheet"].search([]), self.owen), [40, 8, 0, 0])

    def test_what_does_not_count(self):
        self.clock(self.owen, 2, "08:00", "16:00")
        self.clock(self.owen, 3, "08:00", "16:00").sudo().state = "refused"
        self.clock(self.owen, 4, "08:00", "16:00", in_mode="technical")
        self.assertEqual(self.hours(self.sheet(), self.owen), [8, 0, 0, 0])

    def test_time_zone_changed_in_between(self):
        """Five o'clock on Sunday afternoon in Los Angeles is midnight in Reykjavik. An approved sheet keeps the time zone it was made with."""
        midnight = datetime(2026, 3, 9)
        self.env["hr.attendance"].create({"employee_id": self.owen.id, "check_in": midnight, "check_out": midnight + timedelta(hours=5)})
        self.clock(self.theo, 4, "08:00", "16:00")
        self.clock(self.theo, 11, "08:00", "16:00")
        weeks = ((date(2026, 3, 2), date(2026, 3, 8)), (date(2026, 3, 9), date(2026, 3, 15)))
        west, east = "America/Los_Angeles", "Atlantic/Reykjavik"
        for order, zones, kind in ((weeks, (east, west), "on_neither"), (weeks, (west, east), "on_both"),
                                   (weeks[::-1], (west, east), "on_neither"), (weeks[::-1], (east, west), "on_both")):
            self.company.sudo().tz = zones[0]
            one = self.sheet(*order[0])
            one.action_approve()
            self.company.sudo().tz = zones[1]
            two = self.sheet(*order[1])
            self.assertEqual([(issue["kind"], issue["employee"], issue["minutes"]) for issue in two.issues], [(kind, self.owen.id, 300)], (order, zones))
            self.assertIn("5:00", two.sheet["issues"][0]["text"])
            self.assertEqual(sum((one + two).line_ids.mapped("regular_hours")), 16 + {"on_neither": 0, "on_both": 10}[kind])
            two.action_approve()
            self.assertEqual((one.tz, two.tz, two.state), (*zones, "approved"))
            one.action_reopen()  # and now it counts like the other one
            self.assertFalse(one.issues)
            self.assertEqual(sum((one + two).line_ids.mapped("regular_hours")), 21)
            two.action_reopen()
            (one + two).unlink()

    def test_time_off(self):
        self.leave(self.owen, 3, 4)
        self.leave(self.owen, 6, 6, state="confirm")
        self.leave(self.owen, 9, 9, state="refuse")
        self.leave(self.theo, 13, 17)  # goes on after the last day
        self.clock(self.owen, 4, "08:00", "16:00")
        sheet = self.sheet()
        self.assertEqual(self.hours(sheet, self.owen), [8, 0, 0, 16])
        self.assertEqual(self.hours(sheet, self.theo), [0, 0, 0, 8])
        self.assertEqual(list(sheet.line_ids.filtered(lambda one: one.employee_id == self.theo).kinds.values()), [480])
        self.assertEqual(sorted(self.kinds(sheet)), ["both", "leave_waits"])

    def test_meal_breaks_only_in_california(self):
        self.clock(self.owen, 2, "08:00", "17:00")
        sheet = self.sheet()
        self.assertFalse(sheet.issues)
        self.assertEqual(self.hours(sheet, self.owen), [9, 0, 0, 0])
        self.company.pay_rule = "california"
        sheet.action_refresh()
        self.assertEqual((self.kinds(sheet), sheet.line_ids.premiums), (["meal_missed"], 1))
        self.assertEqual(self.hours(sheet, self.owen), [8, 1, 0, 0])

    def test_next_days(self):
        self.assertEqual(self.env["pay.sheet"]._next_days(), (FIRST, LAST), "The last two weeks that are over")
        self.sheet()
        self.assertEqual(self.env["pay.sheet"]._next_days(), (date(2026, 3, 16), date(2026, 3, 29)))
        self.company.pay_period = "half_month"
        self.assertEqual(self.env["pay.sheet"]._next_days(), (date(2026, 3, 16), date(2026, 3, 31)))
        self.env["pay.sheet"].search([]).unlink()
        self.assertEqual(self.env["pay.sheet"]._next_days(), (date(2026, 3, 1), date(2026, 3, 15)))

    # ------------------------------------------------------------ putting it right
    def test_forgotten_overnight(self):
        """Odoo cuts 23 hours into several attendances. Here it is one stretch, and it is put right as one."""
        self.clock(self.theo, 3, "07:30", "06:30", until=4)
        self.clock(self.theo, 4, "07:30", "15:30")
        sheet = self.sheet()
        self.assertEqual((self.kinds(sheet), sheet.issues[0]["minutes"]), (["long"], 23 * 60))
        stretch = sheet.day(self.theo.id, "2026-03-03")["stretches"][0]
        self.assertEqual((stretch["start"], stretch["stop"], stretch["next_day"]), ("07:30", "06:30", True))
        sheet.save_day(self.theo.id, "2026-03-03", [{"ids": stretch["ids"], "start": "07:30", "stop": "16:00", "pause": 30, "gone": False}])
        self.assertFalse(sheet.issues)
        self.assertEqual(self.hours(sheet, self.theo), [16, 0, 0, 0])
        rows = self.env["hr.attendance"].search([("employee_id", "=", self.theo.id)], order="check_in")
        self.assertEqual((rows[0].check_in, rows[-1].check_out), (self.moment(3, "07:30"), self.moment(4, "15:30")))
        self.assertTrue(all(one.check_out <= two.check_in for one, two in zip(rows, rows[1:])), "Nothing overlaps")

    def test_longer_than_a_day(self):
        """The window can only show 8:00 to 14:00. So that is what it becomes, and not thirty hours with a break in them."""
        self.clock(self.theo, 3, "08:00", "14:00", until=4)
        sheet = self.sheet()
        self.assertEqual(self.kinds(sheet), ["impossible"])
        one = sheet.day(self.theo.id, "2026-03-03")["stretches"][0]
        sheet.save_day(self.theo.id, "2026-03-03", [{"ids": one["ids"], "start": one["start"], "stop": one["stop"], "pause": 30, "gone": False}])
        self.assertEqual((self.kinds(sheet), self.hours(sheet, self.theo)[0]), ([], 5.5))

    def test_never_clocked_out(self):
        self.clock(self.theo, 14, "09:00", None)
        sheet = self.sheet()
        self.assertEqual((self.kinds(sheet), self.hours(sheet, self.theo)), (["open"], [0, 0, 0, 0]))
        with self.assertRaisesRegex(UserError, "Theo Banks"):
            sheet.action_approve()
        stretch = sheet.day(self.theo.id, "2026-03-14")["stretches"][0]
        with self.assertRaises(UserError):
            sheet.save_day(self.theo.id, "2026-03-14", [{"ids": stretch["ids"], "start": "09:00", "stop": "", "pause": 0, "gone": False}])
        sheet.save_day(self.theo.id, "2026-03-14", [{"ids": stretch["ids"], "start": "09:00", "stop": "17:00", "pause": 0, "gone": False}])
        sheet.action_approve()
        self.assertEqual((sheet.state, sheet.approved_by_id, self.hours(sheet, self.theo)), ("approved", self.manager, [8, 0, 0, 0]))

    def test_unusual_but_right(self):
        self.clock(self.owen, 5, "05:00", "20:00")
        sheet = self.sheet()
        self.assertEqual(self.kinds(sheet), ["long"])
        sheet.settle(sheet.issues[0]["ids"], sheet.issues[0]["seen"])
        self.assertFalse(sheet.issues)
        ids = sheet.day(self.owen.id, "2026-03-05")["stretches"][0]["ids"]
        sheet.save_day(self.owen.id, "2026-03-05", [{"ids": ids, "start": "04:00", "stop": "20:30", "pause": 45, "gone": False}])
        self.assertFalse(sheet.issues, "Nobody is asked about times that they typed themselves, into however many pieces Odoo cuts them")
        self.assertEqual(sheet.line_ids._minutes()[0], 15.75 * 60)

    def test_only_a_manager_says_that_it_is_right(self):
        """In a new Odoo everybody may change their own times. The question about odd ones is still for whoever approves."""
        self.colleague.sudo().group_ids += self.env.ref("hr_attendance.group_hr_attendance_own")
        self.owen.sudo().user_id = self.colleague
        mine = self.env["hr.attendance"].with_user(self.colleague)
        odd = {"employee_id": self.owen.id, "check_in": self.moment(5, "05:00"), "check_out": self.moment(5, "20:00")}
        with self.assertRaises(AccessError):
            mine.create({**odd, "pay_checked": "yes"})
        with self.assertRaises(AccessError):
            mine.with_context(default_pay_checked="yes").create(odd)
        mine.create(odd)
        rows, sheet = mine.search([("employee_id", "=", self.owen.id)], order="check_in"), self.sheet()  # Odoo has cut it
        with self.assertRaises(AccessError):
            rows.write({"pay_checked": sheet.issues[0]["seen"]})

        settle = lambda issue: sheet.settle(issue["ids"], issue["seen"])
        for change in ({"check_out": self.moment(5, "22:00")}, {"break_duration": 0.75}):
            settle(sheet.issues[0])
            self.assertFalse(sheet.issues)
            rows[-1].write(change)
            sheet.action_refresh()
            self.assertEqual(self.kinds(sheet), ["long"], "Other times are a new question")
        on_the_screen = sheet.issues[0]
        rows[-1].check_out = self.moment(5, "23:00")
        settle(on_the_screen)
        self.assertEqual((self.kinds(sheet), sheet.issues[0]["minutes"]), (["long"], 18 * 60), "Nobody says yes to times that they did not see")

        rows[-1].sudo().out_mode = "auto_check_out"
        with self.assertRaises(AccessError):
            rows[-1].out_mode = "manual"

    def test_add_and_remove(self):
        wrong = self.clock(self.owen, 5, "08:00", "09:00")
        sheet = self.sheet()
        sheet.save_day(self.owen.id, "2026-03-05", [{"ids": wrong.ids, "start": "", "stop": "", "pause": 0, "gone": True},
                                                    {"ids": [], "start": "22:00", "stop": "04:00", "pause": 0, "gone": False}])
        self.assertFalse(wrong.exists())
        self.assertEqual(self.hours(sheet, self.owen), [6, 0, 0, 0], "Until four in the morning")

    # ------------------------------------------------------------ approved is approved
    def test_approved_numbers_stay(self):
        row = self.clock(self.owen, 5, "08:00", "16:00")
        sheet = self.sheet()
        sheet.action_approve()
        self.assertFalse(sheet.sheet["changes"])
        row.check_out = self.moment(5, "15:00")
        self.company.pay_rule = "california"
        self.env.invalidate_all()
        self.assertEqual(self.hours(sheet, self.owen), [8, 0, 0, 0])
        self.assertEqual(sheet.sheet["changes"], [{"name": "Owen Pryce", "was": "8:00", "now": "7:00"}])
        for change in (lambda: sheet.write({"last": date(2026, 3, 14)}), sheet.unlink, lambda: sheet.settle(row.ids, ""),
                       lambda: sheet.save_day(self.owen.id, "2026-03-05", [])):
            with self.assertRaises(UserError):
                change()
        sheet.action_reopen()
        self.assertEqual((self.hours(sheet, self.owen), sheet.rule), ([7, 0, 0, 0], "california"))

    def test_nobody_approves_what_they_have_not_seen(self):
        row = self.clock(self.owen, 5, "08:00", "16:00")
        sheet = self.sheet()
        row.check_out = self.moment(5, "18:00")
        self.assertEqual(sheet.action_approve()["tag"], "display_notification")
        self.assertEqual((sheet.state, self.hours(sheet, self.owen)), ("open", [10, 0, 0, 0]))
        sheet.action_approve()
        self.assertEqual(sheet.state, "approved")

    def test_somebody_else_worked_on_it_since(self):
        """The page of the first manager still shows the numbers from before. It says so with "Approve"."""
        row = self.clock(self.owen, 5, "08:00", "16:00")
        sheet = self.sheet()

        def approve(page):
            answer = sheet.with_context(pay_sheet_shown=page).action_approve()
            self.assertEqual(sheet.state, "open" if answer else "approved")
            return answer

        page = sheet.shown
        sheet.save_day(self.owen.id, "2026-03-05", [{"ids": row.ids, "start": "08:00", "stop": "18:00", "pause": 0, "gone": False}])
        self.assertEqual(approve(page)["tag"], "display_notification", "Other numbers")
        page = sheet.shown
        self.leave(self.owen, 6, 6, "confirm")
        sheet.action_refresh()
        self.assertEqual(approve(page)["tag"], "display_notification", "The same numbers, and a question")
        page = sheet.shown
        sheet.last = date(2026, 3, 14)
        self.assertEqual(approve(page)["tag"], "display_notification", "The same numbers, for other days")
        page = sheet.shown
        row = self.clock(self.owen, 9, "08:00", None)
        self.assertEqual(approve(page)["tag"], "display_notification", "First it shows that a clock-out is missing now")
        with self.assertRaisesRegex(UserError, "Put this right first"):
            approve(sheet.shown)
        row.check_out = self.moment(9, "12:00")
        sheet.action_refresh()
        self.assertFalse(approve(sheet.shown))

    def test_no_day_twice(self):
        """The database sees to it, so it is also true for two people who press the button at the same moment."""
        sheet = self.sheet()
        for first, last in ((LAST, LAST), (date(2026, 2, 20), FIRST), (date(2026, 2, 28), date(2026, 3, 20))):
            with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"):
                self.sheet(first, last)
        later = self.sheet(date(2026, 3, 16), date(2026, 3, 29))
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"):
            later.first = LAST
        with self.assertRaises(UserError):
            self.sheet(date(2026, 4, 1), date(2026, 5, 31))

        other = self.env["res.company"].sudo().create({"name": "Another Nursery"})
        self.assertTrue(sheet.sudo().create({"company_id": other.id, "first": FIRST, "last": LAST}), "Every company has its own")
        sheet.write({"company_id": self.company.id})  # the same one, the way a form can send it
        with self.assertRaises(UserError):
            sheet.sudo().company_id = other

    # ------------------------------------------------------------ who may do what
    def test_rights(self):
        self.clock(self.owen, 5, "08:00", "16:00")
        sheet = self.sheet()
        with self.assertRaises(AccessError):
            sheet.write({"state": "approved"})
        with self.assertRaises(AccessError):
            sheet.line_ids.write({"days": {}})
        later = {"first": date(2026, 3, 16), "last": date(2026, 3, 29)}
        with self.assertRaises(AccessError):
            sheet.create({**later, "state": "approved"})
        with self.assertRaises(AccessError):
            sheet.with_context(default_state="approved").create(later)
        for action in (lambda one: one.read(["sheet"]), lambda one: one.action_approve(), lambda one: one.day(self.owen.id, "2026-03-05"),
                       lambda one: one.settle([], "")):
            with self.assertRaises(AccessError):
                action(sheet.with_user(self.colleague))
        other = self.env["res.company"].sudo().create({"name": "Another Nursery"})
        elsewhere = new_test_user(self.env(su=True), "pay.elsewhere", groups="base.group_user,pay_sheets.group_pay_manager",
                                  company_id=other.id, company_ids=[(6, 0, other.ids)])
        theirs = sheet.with_user(elsewhere).with_context(allowed_company_ids=other.ids)
        self.assertFalse(theirs.search([]))
        with self.assertRaises(AccessError):
            theirs.read(["sheet"])

    def test_somebody_of_another_company(self):
        """A number from the browser can be anybody's. This manager may even see both companies, and still each sheet is for one."""
        other = self.env["res.company"].sudo().create({"name": "Another Nursery"})
        self.manager.sudo().company_ids += other
        self.env = self.env(context={**self.env.context, "allowed_company_ids": (self.company + other).ids})
        marcus = self.env["hr.employee"].sudo().create({"name": "Marcus Bell", "company_id": other.id, "date_version": FIRST, "contract_date_start": FIRST})
        his, mine = self.clock(marcus, 5, "08:00", "16:00"), self.clock(self.owen, 5, "05:00", "20:00")
        sheet = self.sheet()
        change = lambda row: [{"ids": row.ids, "start": "09:00", "stop": "10:00", "pause": 0, "gone": False}]
        for forged in (lambda: sheet.day(marcus.id, "2026-03-05"), lambda: sheet.save_day(marcus.id, "2026-03-05", change(his)),
                       lambda: sheet.save_day(self.owen.id, "2026-03-05", change(his)), lambda: sheet.save_day(self.theo.id, "2026-03-05", change(mine)),
                       lambda: sheet.settle(his.ids, "yes"), lambda: sheet.day(self.owen.id, "2026-03-20"), lambda: sheet.day(0, "2026-03-05")):
            with self.assertRaises(UserError):
                forged()
        self.assertEqual((his.check_in, his.sudo().pay_checked), (self.moment(5, "08:00"), False))
        sheet.action_approve()
        self.owen.sudo().company_id = other
        self.assertTrue(sheet.day(self.owen.id, "2026-03-05")["stretches"], "Whoever is on the sheet stays readable there, wherever they work now")

    def test_changed_to_another_company(self):
        """The hours go where somebody works now. If they were approved before that in the other company, they would be paid twice."""
        self.leave(self.owen, 3, 3)
        for day in (4, 10):
            self.clock(self.owen, day, "08:00", "16:00")
        self.sheet(FIRST, date(2026, 3, 8)).action_approve()
        other = self.env["res.company"].sudo().create({"name": "Another Nursery", "tz": ZONE, "pay_week_start": "1"})
        self.owen.sudo().company_id = other
        sheet = self.env["pay.sheet"].sudo().create({"company_id": other.id, "first": FIRST, "last": LAST})
        self.assertEqual(self.hours(sheet, self.owen), [16, 0, 0, 8])
        issue = sheet.sheet["issues"][0]
        self.assertEqual((len(sheet.issues), issue["kind"], issue["date"], issue["minutes"]), (1, "other_company", "2026-03-03", 16 * 60))
        self.assertNotIn(self.company.name, issue["text"])
        sheet.action_approve()

    def test_somebody_was_deleted(self):
        """There was only a question about them, and it stays on an approved sheet. The sheet can still be opened."""
        self.clock(self.owen, 5, "08:00", "16:00")
        leave = self.leave(self.theo, 6, 6, "confirm")
        sheet = self.sheet()
        sheet.action_approve()
        leave.with_user(self.env.ref("base.user_root")).unlink()
        self.theo.sudo().unlink()
        self.env.invalidate_all()
        self.assertEqual([(issue["name"], issue["kind"]) for issue in sheet.sheet["issues"]], [("Somebody who was deleted", "leave_waits")])
        with self.assertRaises(UserError):
            sheet.day(sheet.issues[0]["employee"], "2026-03-06")
        sheet.action_reopen()
        self.assertFalse(sheet.issues)

    def test_download(self):
        self.owen.sudo().name = "=Owen Pryce"
        self.clock(self.owen, 5, "08:00", "16:30")
        self.leave(self.owen, 6, 6)
        sheet = self.sheet()
        self.authenticate("dana.pay", "dana.pay")
        answer = self.url_open(f"/pay-sheet/{sheet.id}.csv")
        head, row = answer.content.decode("utf-8-sig").splitlines()
        self.assertIn("(not approved)", unquote(answer.headers["Content-Disposition"]))
        self.assertTrue(row.startswith("'=Owen Pryce,"), "A name does not become a formula")
        self.assertIn(",8.50,0.00,0.00,8.00,", row)
        self.assertEqual(len(head.split(",")), len(row.split(",")))
        self.authenticate("owen.pay", "owen.pay")
        self.assertEqual(self.url_open(f"/pay-sheet/{sheet.id}.csv").status_code, 404)


@tagged("post_install", "-at_install")
class TestClocksGoBack(TransactionCase):
    """Apart from the others, because their stopped clock does not know that an hour can come twice."""

    def test_only_the_break(self):
        """On November 2, 2025 the hour from one to two comes twice. Theo left in the second one, and in the window it reads the same."""
        company = self.env["res.company"].create({"name": "Juniper Lane Nursery", "tz": ZONE})
        theo = self.env["hr.employee"].create({
            "name": "Theo Banks", "company_id": company.id, "tz": ZONE, "date_version": date(2025, 1, 6), "contract_date_start": date(2025, 1, 6)})
        came, left = datetime(2025, 11, 1, 22), datetime(2025, 11, 2, 7, 30)  # 17:00 to 01:30, and that is nine and a half hours
        self.env["hr.attendance"].create({"employee_id": theo.id, "check_in": came, "check_out": left})
        sheet = self.env["pay.sheet"].create({"company_id": company.id, "first": date(2025, 10, 27), "last": date(2025, 11, 9)})

        def save(**new):
            one = sheet.day(theo.id, "2025-11-01")["stretches"][0]
            sheet.save_day(theo.id, "2025-11-01", [{**{name: one[name] for name in ("ids", "start", "stop", "pause")}, "gone": False, **new}])
            rows = self.env["hr.attendance"].search([("employee_id", "=", theo.id)], order="check_in")
            return rows[0].check_in, rows[-1].check_out, sheet.line_ids.regular_hours

        self.assertEqual(save(pause=30), (came, left, 9))
        self.assertEqual(save(start="16:00"), (came - timedelta(hours=1), left, 10), "He came earlier, and left when he left")
        self.assertEqual(save(stop="01:45"), (came - timedelta(hours=1), datetime(2025, 11, 2, 6, 45), 9.25), "Typed anew it is the first one")
