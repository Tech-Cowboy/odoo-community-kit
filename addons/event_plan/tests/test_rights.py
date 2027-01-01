import inspect

from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import new_test_user, tagged
from odoo.tools import mute_logger

from .common import PlanCase


@tagged("post_install", "-at_install")
class TestRights(PlanCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.desk = new_test_user(cls.env, "desk", groups="base.group_user,event.group_event_registration_desk")
        cls.guest = new_test_user(cls.env, "guest", groups="base.group_portal")
        cls.boss = new_test_user(cls.env, "boss", groups="base.group_user,project.group_project_manager")
        cls.event = cls.make_event()
        cls.Plan.make(cls.event.id, "checklist", cls.small_list().id)
        cls.tasks = cls.event._plan().task_ids
        cls.partner = cls.env["event.plan.partner"].create({"event_id": cls.event.id, "name": "Band", "phone": "555-0118"})
        cls.cost = cls.env["event.plan.cost"].create({"event_id": cls.event.id, "name": "Band", "planned": 987})
        cls.moment = cls.line(cls, cls.event, "2027-03-06 10:00", "Doors open")
        cls.Plan.new_link(cls.event.id)

    def test_every_method_that_can_be_called_asks_first(self):
        """The list comes from the code, so a method that is added later and forgets to ask makes this test fail."""
        stamp = self.moment.start.isoformat()
        given = {
            "load": [self.event.id], "tick": [self.tasks[0].id, True], "save_task": [self.event.id, False, {"name": "x", "days": 0}],
            "remove_task": [self.tasks[0].id], "call_off": [self.event.id], "pay": [self.cost.id, True],
            "move_says": [self.event.id, "2027-03-06T10:00"], "move": [self.event.id, "2027-03-06T10:00"],
            "choices": [self.event.id], "preview": [self.event.id, "checklist", self.house.id], "make": [self.event.id], "bring_back": [self.event.id],
            "save_as_checklist": [self.event.id, "x"], "save_moment": [self.event.id, False, {"name": "x", "day": "2027-03-06", "clock": "10:00"}],
            "remove_moment": [self.moment.id], "shift": [self.moment.id, stamp, 15], "day_choices": [self.event.id],
            "undo_shift": [self.event.id, []],
            "fill_day": [self.event.id, "checklist", self.house.id], "new_link": [self.event.id], "stop_link": [self.event.id],
            "overview": [],
        }
        ours = {name for part in type(self.env["event.plan"]).__mro__ if "event_plan" in getattr(part, "__module__", "") for name, value in vars(part).items()
                if inspect.isfunction(value) and not name.startswith("_") and not getattr(value, "_api_private", False)}
        self.assertEqual(ours, set(given))
        for name, args in given.items():
            for user in (self.owen, self.lena, self.desk, self.guest, self.boss):
                with self.subTest(method=name, user=user.login), self.assertRaises(AccessError):
                    getattr(self.env["event.plan"].with_user(user), name)(*args)
        self.assertEqual(self.event.with_user(self.dana).plan_says, "0 of 4 done")

    def test_nobody_else_sees_budget_partners_and_link(self):
        for user in (self.owen, self.lena, self.desk, self.guest, self.boss):
            for model in ("event.plan.cost", "event.plan.partner", "event.plan.moment", "event.plan.link",
                          "event.plan.checklist", "event.plan.checklist.line", "event.plan.checklist.moment"):
                with self.subTest(model=model, user=user.login), self.assertRaises(AccessError):
                    self.env[model].with_user(user).search_read([], ["display_name"])
            for field in ("plan_ids", "plan_partner_ids", "plan_cost_ids", "plan_moment_ids", "plan_says"):
                with self.subTest(field=field, user=user.login), self.assertRaises(AccessError):
                    self.event.with_user(user).read([field])
        with self.assertRaises(AccessError):
            self.event.with_user(self.desk).action_open_plan()

    def test_everybody_with_a_task_sees_that_task(self):
        self.tasks[1].user_ids = self.owen
        mine = self.env["project.task"].with_user(self.owen).search([("id", "in", self.tasks.ids)])
        self.assertEqual(mine, self.tasks[1])
        self.assertEqual(mine.event_when, "2 days before: Spring open house")
        with self.assertRaises(AccessError):
            self.tasks[0].with_user(self.owen).read(["name"])
        with self.assertRaises(AccessError):
            mine.write({"name": "Only Project users change tasks"})
        self.tasks[2].user_ids = self.lena
        self.tasks[2].with_user(self.lena).state = "1_done"
        self.assertEqual(self.Plan.load(self.event.id)["counts"]["done"], 1, "Ticked in Odoo's own app, done here")

    def test_whoever_runs_events_sees_no_other_project(self):
        other = self.env["project.project"].create({
            "name": "Wages", "privacy_visibility": "followers", "task_ids": [Command.create({"name": "Raise for Owen"})]})
        self.assertFalse(self.env["project.project"].with_user(self.dana).search([("id", "=", other.id)]))
        self.assertFalse(self.env["project.task"].with_user(self.dana).search([("project_id", "=", other.id)]))
        with self.assertRaises(AccessError):
            other.with_user(self.dana).event_id = self.event
        with self.assertRaises((AccessError, UserError)):
            self.Plan.save_task(self.event.id, other.task_ids.id, {"name": "Mine", "days": 0})
        with self.assertRaises((AccessError, UserError)):
            self.Plan.tick(other.task_ids.id, True)

    def test_a_project_is_tied_to_an_event_only_by_whoever_runs_events(self):
        bare = self.make_event(name="Bare")
        projects = self.env["project.project"].with_user(self.boss)
        with self.assertRaises(AccessError):
            projects.create({"name": "Sneaky", "event_id": bare.id})
        with self.assertRaises(AccessError):
            projects.with_context(default_event_id=bare.id).create({"name": "Sneaky"})
        with self.assertRaises(AccessError):
            projects.create({"name": "Later"}).write({"event_id": bare.id})

    def test_nobody_writes_a_link_by_hand(self):
        links = self.env["event.plan.link"].with_user(self.dana)
        event = self.make_event(name="Easy key")
        with self.assertRaises(AccessError):
            links.create({"event_id": event.id, "key": "easy"})
        with self.assertRaises(AccessError):
            links.search([("event_id", "=", self.event.id)]).write({"key": "easy"})
        self.Plan.with_context(default_key="easy" * 6).new_link(event.id)
        self.assertNotIn("easy", links.search([("event_id", "=", event.id)]).key)

    def test_a_task_that_is_not_kept_yet_tells_nothing(self):
        """The page can ask for computed fields with made-up values. This one answers only for tasks that exist."""
        asked = self.env["project.task"].with_user(self.lena).onchange(
            {"project_id": self.event._plan().id, "name": "x"}, ["project_id"], {"event_when": {}, "project_id": {}})
        self.assertFalse(asked["value"].get("event_when"))

    def test_other_companies(self):
        there = self.env["res.company"].create({"name": "Second garden"})
        event = self.make_event(name="There", company_id=False)
        event.sudo().company_id = there
        self.env["event.plan.cost"].create({"event_id": event.id, "name": "Secret of the second garden", "planned": 5})
        checklist = self.env["event.plan.checklist"].create({"name": "Only there", "company_id": there.id})
        self.env.flush_all()
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            self.Plan.load(event.id)
        with self.assertRaises(AccessError):
            self.Plan.preview(self.event.id, "checklist", checklist.id)
        for model in ("event.plan.cost", "event.plan.checklist"):
            self.assertFalse(self.env[model].with_user(self.dana).search([("display_name", "like", "there")]))
        self.assertNotIn("There", [card["name"] for card in self.overview()["events"]])
        self.dana.write({"company_ids": [Command.link(there.id)]})
        plans = self.Plan.with_context(allowed_company_ids=(there | self.env.company).ids)
        self.assertEqual(plans.make(event.id)["counts"]["all"], 0)
        self.assertEqual(event._plan().company_id, there)

    def test_things_that_are_gone(self):
        gone = self.make_event(name="Gone")
        number = gone.id
        gone.with_user(self.eva).unlink()
        with self.assertRaisesRegex(UserError, "isn't there any more"):
            self.Plan.load(number)
        with self.assertRaisesRegex(UserError, "isn't there any more"):
            self.Plan.tick(self.tasks[-1].id + 999999, True)
        with self.assertRaises(UserError), mute_logger("odoo.http"):
            self.Plan.preview(self.event.id, "res.users", 2)
