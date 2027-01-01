from datetime import timedelta

from psycopg2.errors import CheckViolation

from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import tagged
from odoo.tools import mute_logger

from ..examples import CHECKLISTS
from .common import CHICAGO, PlanCase, local


@tagged("post_install", "-at_install")
class TestChecklist(PlanCase):

    def test_examples_are_there_once(self):
        lists = self.env["event.plan.checklist"].search([])
        self.assertEqual(lists.mapped("name"), [str(example["name"]) for example in CHECKLISTS])
        self.assertEqual(self.house.line_count, 40, "The open house takes forty small things")
        self.assertTrue(all(one.moment_ids for one in lists))
        lists[0].line_ids[0].name = "Our own words"
        self.env["event.plan.checklist"]._add_examples()
        self.assertEqual(self.env["event.plan.checklist"].search([]), lists, "A second time adds nothing")
        self.assertEqual(lists[0].line_ids[0].name, "Our own words")

    def test_lines_stand_in_the_order_of_the_days(self):
        self.assertEqual(self.small_list().line_ids.mapped("offset"), [-10, -2, 0, 3])
        ranks = self.house.moment_ids.mapped("rank")
        self.assertEqual(ranks, sorted(ranks))
        self.assertEqual(self.house.moment_ids[-1].side, "after_end")

    def test_copy_keeps_everything(self):
        copy = self.house.copy()
        self.assertEqual((copy.name, copy.line_count, copy.moment_count), ("Open house (copy)", 40, 12))
        self.assertEqual(copy.line_ids.mapped("name"), self.house.line_ids.mapped("name"))
        self.assertEqual(copy.moment_ids.mapped("name"), self.house.moment_ids.mapped("name"))
        self.assertEqual(self.house.copy({"name": "Ours"}).name, "Ours")

    def test_areas_are_used_again(self):
        self.assertEqual(self.env["event.plan.checklist"]._area("GROUNDS"), self.env["project.tags"].search([("name", "=", "Grounds")]))
        self.assertEqual(self.env["event.plan.checklist"]._area("100%_").name, "100%_", "Signs in a name are no wild cards")
        colors = [self.env["event.plan.checklist"]._area(name).color for name in ("Lights", "Shuttle bus", "Prizes")]
        self.assertEqual(len(set(colors) - {1}), 3, "New areas don't look the same, and none looks like something late")

    def test_plan_becomes_a_checklist_and_a_plan_again(self):
        event = self.make_event()
        self.Plan.make(event.id, "checklist", self.house.id)
        self.Plan.fill_day(event.id, "checklist", self.house.id)
        named = {task.name.split()[0]: task for task in event._plan().task_ids}
        named["Mow,"].user_ids, named["Remind"].state = self.owen, "1_canceled"
        event._plan().task_ids.filtered(lambda task: task.name.startswith("Order bags")).unlink()
        made = self.env["event.plan.checklist"].browse(self.Plan.save_as_checklist(event.id, " Our  spring ")["id"])
        self.assertEqual((made.name, made.line_count, made.moment_count), ("Our spring", 38, 12), "Without what was deleted or called off")
        self.assertEqual(made.line_ids.filtered(lambda line: line.name.startswith("Mow")).user_id, self.owen)
        self.assertFalse(made.line_ids.filtered(lambda line: line.name.startswith("Water")).user_id,
                         "Whatever the organizer did herself goes to the next organizer")
        kept = self.house.line_ids.filtered(lambda line: not line.name.startswith(("Order bags", "Remind")))
        self.assertEqual(sorted(made.line_ids.mapped("offset")), sorted(kept.mapped("offset")))
        self.assertEqual({(line.name, line.hint) for line in made.line_ids} - {(line.name, line.hint) for line in self.house.line_ids}, set())
        other = self.make_event(ahead=90, start="12:00", hours=4, name="Another")
        self.Plan.fill_day(other.id, "checklist", made.id)
        day = local(other.date_begin, CHICAGO)
        self.assertEqual(self.lines(other)[0][0], f"{day:%m-%d} 10:00", "Two hours before the start")
        self.assertEqual(self.lines(other)[-1][0], f"{day:%m-%d} 16:15", "A quarter of an hour after the end, though this event is shorter")

    def test_an_empty_plan_is_no_checklist(self):
        event = self.make_event()
        self.Plan.make(event.id)
        with self.assertRaisesRegex(UserError, "no tasks"):
            self.Plan.save_as_checklist(event.id, "Empty")
        self.Plan.save_task(event.id, False, {"name": "One", "days": -3})
        with self.assertRaisesRegex(UserError, "a name"):
            self.Plan.save_as_checklist(event.id, "  ")

    def test_who_usually_does_it(self):
        checklist = self.small_list(Early={"user_id": self.owen.id}, Close={"user_id": self.lena.id})
        self.lena.active = False
        event = self.make_event()
        self.Plan.make(event.id, "checklist", checklist.id)
        who = {task.name: task.user_ids for task in event._plan().task_ids}
        self.assertEqual(who["Early"], self.owen)
        self.assertEqual(who["Close"], self.dana, "Lena left, so the organizer gets it")
        self.assertEqual(who["Day"], self.dana)

    def test_days_are_positive(self):
        with self.assertRaises(CheckViolation), mute_logger("odoo.sql_db"):
            self.env["event.plan.checklist"].create({"name": "Wrong", "line_ids": [Command.create({"name": "x", "days": -3})]}).flush_recordset()

    def test_distance_over_the_weekend_when_clocks_change(self):
        """From October to March: the same hour on the clock, not the same number of hours."""
        autumn = self.make_event(name="Fall", ahead=0)
        autumn.write({"date_begin": self.at("2026-10-31 10:00"), "date_end": self.at("2026-11-01 16:00")})
        self.line(autumn, "2026-11-01 09:00", "Second morning")
        self.line(autumn, "2026-10-31 08:00", "First morning")
        spring = self.make_event(name="Spring")
        spring.write({"date_begin": self.at("2027-03-13 10:00"), "date_end": self.at("2027-03-14 16:00")})
        self.Plan.fill_day(spring.id, "event", autumn.id)
        self.assertEqual([line[0] for line in self.lines(spring)], ["03-13 08:00", "03-14 09:00"])
        self.assertEqual(spring.date_end - spring.date_begin, timedelta(hours=29))
