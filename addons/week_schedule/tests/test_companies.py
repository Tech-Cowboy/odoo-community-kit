"""Two companies in two time zones: neither sees nor changes anything of the other one, and each has its own clock."""
from datetime import timedelta

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestCompanies(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if cls.env["week.schedule"]._shift_model() != "week.shift":
            raise cls.skipTest(cls, "The shifts of another package follow its own rules. With week_schedule_bridge, all of them belong to one company, and that is tested there.")
        cls.east = cls.env.company
        cls.east.tz = "America/New_York"
        cls.west = cls.env["res.company"].create({"name": "Juniper Lane West", "tz": "America/Los_Angeles"})
        cls.env["week.usual"].search([]).unlink()
        cls.env[cls.env["week.schedule"]._shift_model()].search([]).unlink()
        cls.boss_east = new_test_user(cls.env, "week_boss_east", groups="base.group_user,hr.group_hr_user", company_id=cls.east.id, company_ids=[(6, 0, cls.east.ids)])
        cls.boss_west = new_test_user(cls.env, "week_boss_west", groups="base.group_user,hr.group_hr_user", company_id=cls.west.id, company_ids=[(6, 0, cls.west.ids)])
        cls.staff_west = new_test_user(cls.env, "week_staff_west", groups="base.group_user", company_id=cls.west.id, company_ids=[(6, 0, cls.west.ids)])
        cls.dana, cls.lena, cls.ben = cls.env["hr.employee"].create([
            {"name": "Dana", "company_id": cls.east.id}, {"name": "Lena", "company_id": cls.east.id}, {"name": "Ben", "company_id": cls.west.id, "user_id": cls.staff_west.id}])
        cls.week = cls.env["week.schedule"].with_context(allowed_company_ids=cls.east.ids)
        today = cls.week._today()
        cls.monday = today - timedelta(days=today.weekday()) + timedelta(days=7)

    def shift(self, user, day=0, start=9, stop=17, people=None, **more):
        week, date = self.env["week.schedule"].with_user(user), self.monday + timedelta(days=day)
        return week.env[week._shift_model()].create({
            "name": "Desk", "start": week._at(date, start), "stop": week._at(date, stop), "employee_ids": [(6, 0, people.ids if people else [])], **more}).sudo()

    def test_a_shift_belongs_to_the_company_of_its_people(self):
        shift = self.shift(self.boss_east, people=self.dana)
        empty = self.shift(self.boss_west)
        self.assertEqual((shift.company_id, empty.company_id), (self.east, self.west))
        self.assertEqual(self.env["week.usual"].create({"employee_id": self.ben.id, "weekday": "1", "hour_from": 8, "hour_to": 12, "name": "Desk"}).company_id, self.west)
        both = shift.with_context(allowed_company_ids=(self.east + self.west).ids).with_user(self.env.ref("base.user_admin"))
        both.env.user.company_ids = self.east + self.west
        with self.assertRaises(ValidationError):  # nobody of the other company joins them
            both.write({"needed": 2, "employee_ids": [(4, self.ben.id)]})
        shift.invalidate_recordset()
        both.employee_ids = self.ben
        self.assertEqual(shift.company_id, self.west, "it goes with whoever does it")

    def test_an_update_does_not_stop_at_an_old_shift_of_two_companies(self):
        """The first version let people of two companies share one. The update fills in the company of every shift."""
        shift = self.shift(self.boss_east, people=self.dana, needed=2)
        self.env.flush_all()
        self.env.cr.execute("INSERT INTO hr_employee_week_shift_rel (week_shift_id, hr_employee_id) VALUES (%s, %s)", [shift.id, self.ben.id])
        self.env.invalidate_all()
        self.env.add_to_compute(shift._fields["company_id"], shift)
        self.env.flush_all()
        self.assertEqual((shift.company_id, shift.employee_ids), (self.east, self.dana + self.ben))
        with self.assertRaises(ValidationError):  # but nobody makes a new one like that
            shift.company_id = self.west

    def test_nobody_reads_or_changes_the_other_company(self):
        shift = self.shift(self.boss_east, people=self.dana, note="Safe code")
        usual = self.env["week.usual"].create({"employee_id": self.dana.id, "weekday": "1", "hour_from": 8, "hour_to": 12, "name": "Desk"})
        own, mine = self.shift(self.boss_west), self.env["week.usual"].create({"employee_id": self.ben.id, "weekday": "6", "hour_from": 8, "hour_to": 12, "name": "Loading"})
        first, moments = str(self.monday), (str(shift.start), str(shift.stop))
        self.assertEqual([row["name"] for row in self.week.with_user(self.staff_west).with_context(allowed_company_ids=self.west.ids).page(first)["shifts"]], ["Desk", "Loading"])
        west = self.week.with_user(self.boss_west).with_context(allowed_company_ids=self.west.ids)
        self.assertEqual({row["name"]: row["count"] for row in west.kinds()}["Desk"], 1, "only what the own company does")
        self.assertEqual([row["name"] for row in west.people(*moments, shift.id)], ["Ben"])
        self.assertFalse([row for row in west.people(*moments, shift.id) if row["on"]])
        self.assertEqual([person["name"] for person in west.usual()["people"]], ["Ben"])
        seen = west.env[shift._name]
        self.assertFalse(seen.search([("id", "=", shift.id)]))
        self.assertFalse(west.env["week.usual"].search([("id", "=", usual.id)]))
        line = {"name": "Spy", "hour_from": 18, "hour_to": 19}
        for number, (error, call) in enumerate((
                (UserError, lambda: west.check(self.dana.id, *moments)), (UserError, lambda: west.add({**line, "days": [first], "person": self.dana.id})),
                (UserError, lambda: west.add({**line, "days": [first], "person": self.dana.id, "weekly": True})),
                (UserError, lambda: west.save_usual({**line, "employee_id": self.dana.id}, None, ["3"])), (AccessError, lambda: west.save_usual({"note": "Spy"}, usual.id)),
                (AccessError, lambda: west.drop_usual(usual.id)), (AccessError, lambda: west.put(shift.id, [], [])),
                (AccessError, lambda: seen.browse(shift.id).write({"name": "Spy"})), (AccessError, lambda: seen.browse(shift.id).unlink()), (AccessError, lambda: seen.browse(shift.id).read(["note"])),
                (AccessError, lambda: seen.browse(own.id).write({"company_id": self.east.id})), (AccessError, lambda: seen.create({"name": "Spy", "start": moments[0], "stop": moments[1], "company_id": self.east.id})),
                (AccessError, lambda: west.env["week.usual"].create({**line, "employee_id": self.dana.id, "weekday": "4"})),
                (AccessError, lambda: west.env["week.usual"].browse(mine.id).write({"employee_id": self.dana.id})))):
            with self.subTest(call=number), self.assertRaises(error), self.env.cr.savepoint():
                call()
                self.env.flush_all()
        west.take_back(shift.ids)
        self.assertTrue(shift.exists())
        self.assertEqual((shift.name, shift.employee_ids, usual.exists(), own.company_id), ("Desk", self.dana, usual, self.west))

    def test_staff_sign_up_in_their_own_company_only(self):
        shift, own = self.shift(self.boss_east, is_open=True), self.shift(self.boss_west, is_open=True)
        with self.assertRaises(AccessError):
            shift.with_user(self.staff_west).action_take()
        self.staff_west.company_ids = self.east + self.west  # may look at both, but works for one
        self.assertFalse(shift.with_user(self.staff_west).with_context(allowed_company_ids=(self.east + self.west).ids).can_take)
        own.with_user(self.staff_west).with_context(allowed_company_ids=(self.east + self.west).ids).action_take()
        self.assertEqual(own.employee_ids, self.ben)

    def test_last_week_is_copied_for_the_own_company(self):
        self.shift(self.boss_east, people=self.dana)
        self.shift(self.boss_east, 1)
        self.shift(self.boss_west, people=self.ben)
        self.shift(self.boss_west, 1)
        week = self.week.with_user(self.boss_east)
        first = str(week._week_of(self.monday + timedelta(days=1)) + timedelta(days=7))
        copied = self.env[week._shift_model()].browse(week.copy_week(first)["ids"])
        self.assertEqual(sorted(copied.mapped("employee_ids.name")), ["Dana"])
        self.assertEqual((len(copied), copied.company_id), (2, self.east))
        both = self.env.ref("base.user_admin")
        both.company_ids = self.east + self.west
        copied = copied.browse(self.week.with_user(both).with_context(allowed_company_ids=(self.east + self.west).ids).copy_week(first)["ids"])
        self.assertEqual((len(copied), copied.company_id, copied.employee_ids), (2, self.west, self.ben), "whoever looks at both copies what is still missing")

    def test_every_company_has_its_own_clock_on_the_page(self):
        both = self.week.with_context(allowed_company_ids=(self.east + self.west).ids)
        self.assertEqual((both.clock(), both.with_company(self.west).clock()), ("America/New_York", "America/Los_Angeles"))
        self.assertEqual({row["name"]: row["clock"] for row in both.usual()["people"] if row["name"] in ("Dana", "Ben")}, {"Dana": "", "Ben": "America/Los_Angeles"})
        with self.assertRaisesRegex(UserError, "Los_Angeles"):  # nine by which clock?
            both.add({"name": "Desk", "days": [str(self.monday)], "hour_from": 9, "hour_to": 17, "person": self.ben.id, "weekly": True})
        shift = both.env[both._shift_model()].browse(both.add({"name": "Desk", "days": [str(self.monday)], "hour_from": 9, "hour_to": 17, "person": self.ben.id}))
        self.assertEqual((both._local(shift.start).hour, shift.company_id), (9, self.west))

    def test_the_night_goes_by_the_clock_of_each_company(self):
        usual = self.env["week.usual"].create([
            {"employee_id": person.id, "weekday": "1", "hour_from": 6, "hour_to": 14, "name": "Desk"} for person in (self.dana, self.ben)])
        shifts = self.env[self.week._shift_model()]
        shifts.search([("usual_id", "in", usual.ids)]).with_context(from_usual=True).unlink()
        usual.with_user(self.env.ref("base.user_root")).with_context(allowed_company_ids=False)._cron_fill()
        for line, company in zip(usual, (self.east, self.west)):
            made = shifts.search([("usual_id", "=", line.id)])
            self.assertIn(len(made), (3, 4))
            self.assertEqual({self.week.with_company(company)._local(one.start).strftime("%a %H:%M") for one in made}, {"Tue 06:00"})
            self.assertEqual(made.company_id, company)
