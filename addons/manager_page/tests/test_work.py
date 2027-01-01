from datetime import datetime, timedelta

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import new_test_user, tagged

from .common import PAGE, ManagerCase

NOW = "2026-03-07 18:00:00"  # noon on the day before the clocks change in Chicago


@tagged("post_install", "-at_install")
class TestTasks(ManagerCase):
    def setUp(self):
        super().setUp()
        self.needs("project.task")
        self.startClassPatcher(freeze_time(NOW))
        self.users["lena"].group_ids += self.env.ref("project.group_project_user")
        self.project = self.env["project.project"].create({"name": "Spring opening", "privacy_visibility": "employees"})

    def task(self, name="Order labels", who="lena", due=datetime(2026, 3, 5, 23), **more):
        return self.env["project.task"].create({
            "name": name, "project_id": self.project.id, "user_ids": [(6, 0, self.users[who].ids if who else [])], "date_deadline": due, **more})

    def test_tomorrow_at_the_same_time(self):
        task = self.task()
        row = self.row("dana", "late_tasks", task)
        self.assertEqual((row["text"], row["late"], row["day"]), ("Spring opening. Lena Test", "2 days late", "2026-03-05"))
        answer = self.press("dana", "late_tasks", task, "tomorrow")
        self.assertEqual(task.date_deadline, datetime(2026, 3, 8, 22), "Five in the afternoon, although the clocks change in that night")
        self.assertEqual(self.part("dana", "late_tasks")["count"], 0)
        self.undo("dana", "late_tasks", task, "tomorrow", answer)
        self.assertEqual(task.date_deadline, datetime(2026, 3, 5, 23))

    def test_done(self):
        task = self.task()
        answer = self.press("dana", "late_tasks", task, "done")
        self.assertEqual(task.state, "1_done")
        self.undo("dana", "late_tasks", task, "done", answer)
        self.assertEqual(task.state, "01_in_progress")

    def test_who_is_offered_follows_the_records_company(self):
        """With two companies open, "Who does it?" is the people of the record's own company, not whoever is in the first one."""
        other = self.env["res.company"].create({"name": "The Second Nursery"})
        them = new_test_user(self.env, "far-test", groups="base.group_user,project.group_project_user",
                             company_id=other.id, company_ids=[(6, 0, other.ids)], name="Far Away")
        here = [row["id"] for row in self.env["manager.part.late_tasks"]._users("base.group_user", None, self.env.company)]
        there = [row["id"] for row in self.env["manager.part.late_tasks"]._users("base.group_user", None, other)]
        self.assertNotIn(them.id, here, "not offered for a record of the first company")
        self.assertIn(them.id, there, "offered for a record of their own company")

    def test_one_that_repeats(self):
        """The next one is made at once, so there is a question before and no Undo after."""
        task = self.task(recurring_task=True, repeat_interval=1, repeat_unit="week", repeat_type="forever")
        self.assertEqual([button.get("ask") for button in self.row("dana", "late_tasks", task)["buttons"]], [None, "sure"])
        self.assertNotIn("undo", self.press("dana", "late_tasks", task, "done"))
        self.assertEqual(self.env["project.task"].search_count([("name", "=", task.name)]), 2)

    def test_late_and_nobody_has_it(self):
        """It is on the page once, not twice. After it is given to somebody it is still late, so it stays, with the name."""
        task = self.task(who=None)
        self.assertEqual((self.part("dana", "late_tasks")["count"], self.part("dana", "free_tasks")["count"]), (1, 0))
        answer = self.press("dana", "late_tasks", task, "give", self.users["lena"].id)
        self.assertFalse(answer["gone"])
        self.assertIn("Lena Test", self.row("dana", "late_tasks", task)["text"])
        self.undo("dana", "late_tasks", task, "give", answer)
        self.assertFalse(task.user_ids)

    def test_nobody_has_it(self):
        task, without_a_day = self.task("Orchid cards", None, datetime(2026, 3, 12, 22)), self.task("Someday", None, False)
        self.assertEqual({row["id"] for row in self.part("dana", "free_tasks")["rows"]}, {task.id, without_a_day.id})
        people = self.by("owen").people("manager.part.free_tasks", task.id)["people"]
        self.assertEqual((people[0]["name"], people[0]["me"]), ("Owen Test", True))
        answer = self.press("owen", "free_tasks", task, "take")
        self.assertEqual(task.user_ids, self.users["owen"])
        self.undo("owen", "free_tasks", task, "take", answer)
        self.assertFalse(task.user_ids)
        self.press("owen", "free_tasks", task, "give", self.users["lena"].id)
        self.assertEqual(task.user_ids, self.users["lena"])

    def test_undo_takes_them_off_it_again(self):
        """Whoever gets a task follows it, and so may read it in a private project. After Undo they don't any more, and they are told."""
        self.project.privacy_visibility = "followers"
        task, lena = self.task(who=None, due=False), self.users["lena"]
        self.assertFalse(task.with_user(lena).has_access("read"))
        answer = self.press("dana", "free_tasks", task, "give", lena.id)
        self.assertTrue(task.with_user(lena).has_access("read"))
        self.assertIn("Lena Test got a message", self.undo("dana", "free_tasks", task, "give", answer)["say"])
        self.env.transaction.invalidate_access_cache()
        self.assertFalse(task.with_user(lena).has_access("read"))
        self.assertNotIn(lena.partner_id, task.message_partner_ids)
        self.assertIn("isn't yours after all", self.told(lena, task)[-1])

    def test_undo_leaves_who_followed_before(self):
        task, lena = self.task(who=None, due=False), self.users["lena"]
        task.message_subscribe(lena.partner_id.ids)
        self.undo("dana", "free_tasks", task, "give", self.press("dana", "free_tasks", task, "give", lena.id))
        self.assertIn(lena.partner_id, task.message_partner_ids)

    def test_done_ones_and_templates_dont_wait(self):
        self.task(state="1_done")
        self.task(who=None, due=False, is_template=True)
        self.assertEqual((self.part("dana", "late_tasks")["count"], self.part("dana", "free_tasks")["count"]), (0, 0))

    def test_only_those_they_may_change(self):
        """In Odoo, everybody at work may read the tasks of an open project. Without rights in Project, they don't wait for somebody."""
        kim = self.join("kim", PAGE)
        late, soon = self.task(), self.task("Water the seedlings", due=datetime(2026, 3, 9, 18))
        self.assertTrue((late + soon).with_user(kim).has_access("read"))
        self.assertEqual(self.part("kim", "late_tasks")["count"], 0)
        texts = {who: [thing["text"] for day in self.by(who).show()["week"] for thing in day["things"]] for who in ("dana", "kim")}
        self.assertEqual(texts, {"dana": ["Due: Water the seedlings"], "kim": []}, "Nor are they in her week")
        if self.env["project.task"].with_user(kim).has_access("write"):  # with Odoo's To-do, everybody has some of their own
            self.assertEqual(self.press("kim", "late_tasks", late, "done")["say"], "It still waits, but you may not change it.")
            self.env["project.task"].with_user(kim).create({"name": "Call the bank", "date_deadline": late.date_deadline, "user_ids": [(6, 0, kim.ids)]})
            self.assertEqual([row["title"] for row in self.part("kim", "late_tasks")["rows"]], ["Call the bank"])
            self.assertEqual([row["title"] for row in self.part("dana", "late_tasks")["rows"]], ["Order labels"])

    def test_a_manager_with_half_of_the_rights(self):
        """Owen may work with tasks and repairs, and with nothing else. The rest isn't on his page, and he can't answer it over the API."""
        self.task()
        names = {part["name"].split(".")[-1] for area in self.by("owen").show()["areas"] for part in area["parts"]}
        self.assertIn("late_tasks", names)
        self.assertLessEqual(names, {"late_tasks", "free_tasks", "repairs"})
        for part, model in (("time_off", "hr.leave"), ("clocks", "hr.attendance"), ("leads", "crm.lead"), ("follow_ups", "crm.lead"),
                            ("orders", "purchase.order"), ("deliveries", "purchase.order"), ("expenses", "staff.cost")):
            if model in self.env:
                with self.assertRaisesRegex(UserError, "isn't on your page"):
                    self.by("owen").answer(f"manager.part.{part}", 1, "approve")


@tagged("post_install", "-at_install")
class TestRepairs(ManagerCase):
    def setUp(self):
        super().setUp()
        self.needs("maintenance.request")
        team = self.env["maintenance.team"].create({"name": "Repairs", "member_ids": [(6, 0, (self.users["owen"] | self.users["dana"]).ids)]})
        self.pump = self.env["maintenance.request"].create({"name": "The pump leaks", "maintenance_team_id": team.id, "user_ids": False, "priority": "3"})
        self.pump.user_ids = False

    def test_give_it_to_somebody(self):
        self.assertEqual(self.row("dana", "repairs", self.pump)["late"], "Can't wait")
        people = self.by("dana").people("manager.part.repairs", self.pump.id)["people"]
        self.assertEqual({person["name"] for person in people}, {"Owen Test", "Dana Test"}, "The team of the machine")
        answer = self.press("dana", "repairs", self.pump, "give", self.users["owen"].id)
        self.assertEqual((self.pump.user_ids, answer["gone"]), (self.users["owen"], True))
        self.assertIn("Owen Test takes care of it", self.press("dana", "repairs", self.pump, "works")["say"])
        self.undo("dana", "repairs", self.pump, "give", answer)
        self.assertFalse(self.pump.user_ids)

    def test_it_works_again(self):
        answer = self.press("owen", "repairs", self.pump, "works")
        self.assertEqual(self.pump.state, "done")
        self.undo("owen", "repairs", self.pump, "works", answer)
        self.assertEqual((self.pump.state, bool(self.pump.user_ids), self.part("owen", "repairs")["count"]), ("normal", False, 1))

    def test_undo_takes_them_off_it_again(self):
        """Odoo's own Maintenance tells nobody. With Easy Repairs they got a message, so they get one about the Undo too."""
        owen, followers = self.users["owen"], self.pump.message_partner_ids
        answer = self.press("dana", "repairs", self.pump, "give", owen.id)
        self.assertIn(owen.partner_id, self.pump.message_partner_ids)
        told = self.told(owen, self.pump)
        self.undo("dana", "repairs", self.pump, "give", answer)
        self.assertEqual(self.pump.message_partner_ids, followers)
        self.assertEqual("isn't yours after all" in "".join(self.told(owen, self.pump)), bool(told))

    def test_one_that_repeats(self):
        """The next one is made at once, so there is a question before and no Undo after. Otherwise the same care would be planned twice."""
        self.pump.write({"maintenance_type": "preventive", "recurring_maintenance": True, "repeat_interval": 1, "repeat_unit": "week",
                         "repeat_type": "forever", "schedule_date": fields.Datetime.now()})
        self.assertEqual([button.get("ask") for button in self.row("dana", "repairs", self.pump)["buttons"]], ["who", "sure"])
        self.assertNotIn("undo", self.press("dana", "repairs", self.pump, "works"))
        self.assertEqual(self.env["maintenance.request"].search_count([("name", "=", self.pump.name)]), 2)

    def test_what_is_planned_for_later_doesnt_wait(self):
        self.pump.schedule_date = fields.Datetime.now() + timedelta(days=30)
        self.assertEqual(self.part("dana", "repairs")["count"], 0)
