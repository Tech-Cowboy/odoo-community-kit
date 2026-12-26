from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from odoo.addons.staff_bridge.models.enterprise import EnterpriseError

from .common import ALEX, DANA, ME, Case


@tagged("post_install", "-at_install")
class TestTasks(Case):

    def setUp(self):
        super().setUp()
        self.number_of_task = self.make_there("Water the seedlings", date_deadline="2030-05-01 16:00:00")
        self.project = self.link()
        self.task = self.ours(self.number_of_task)
        self.row = self.there.rows["project.task"][self.number_of_task]
        self.there.written()

    def test_done_here_is_done_there(self):
        self.task.write({"state": "1_done", "stage_id": self.project.type_ids.filtered(lambda stage: stage.name == "Done").id})
        self.run_queue()
        self.assertEqual((self.row["state"], self.row["stage_id"]), ("1_done", self.stages["Done"]))
        self.assertEqual(self.there.written(), [("project.task", "write")])
        self.arrive("task", self.number_of_task)
        self.assertFalse(self.there.written(), "the echo of our own change is the end of it")
        self.task.state = "01_in_progress"
        self.run_queue()
        now = (self.row["state"], self.row["stage_id"])
        self.assertEqual(now, ("01_in_progress", self.stages["Done"]), "the stage is not sent again if only the state changed")
        self.assertNotIn("stage_id", self.there.calls[-3][2].get("vals", {}))

    def test_nobody_chooses_the_number(self):
        """Whatever has that number over there would be archived when the task here is deleted, for example."""
        tasks = self.tasks.with_user(self.dana)
        for wrong in (lambda: self.task.with_user(self.dana).write({"bridge_number": 7}), lambda: self.project.with_user(self.dana).write({"bridge_number": 7}),
                      lambda: tasks.create({"name": "Mine", "project_id": self.project.id, "bridge_number": 7}),
                      lambda: tasks.with_context(default_bridge_number=7).create({"name": "Mine", "project_id": self.project.id})):
            self.assertRaises(AccessError, wrong)
        mine = tasks.create({"name": "Mine", "project_id": self.project.id})
        self.run_queue()
        self.assertEqual(self.theirs(mine)["name"], "Mine")

    def test_a_stage_there_keeps_its_state(self):
        """In Odoo, moving a task to another stage makes it "in progress" again, unless the state is written at the same time."""
        self.there.put("project.task", self.number_of_task, stage_id=self.stages["Doing"], state="03_approved")
        self.arrive("task", self.number_of_task)
        self.assertEqual((self.task.stage_id.name, self.task.state), ("Doing", "03_approved"))
        self.there.put("project.task", self.number_of_task, state="1_canceled")
        self.arrive("task", self.number_of_task)
        self.assertEqual(self.task.state, "1_canceled")

    def test_both_sides_change(self):
        self.task.name = "Water all seedlings"
        self.there.put("project.task", self.number_of_task, date_deadline="2030-05-02 16:00:00", description="<p>Not the cacti</p>")
        self.run_queue()
        now = (self.task.name, str(self.task.date_deadline), self.row["name"])
        self.assertEqual(now, ("Water all seedlings", "2030-05-02 16:00:00", "Water all seedlings"))
        self.assertIn("Not the cacti", self.task.description)
        self.task.name = "Ours"
        self.there.put("project.task", self.number_of_task, name="Theirs")
        self.arrive("task", self.number_of_task)
        self.assertEqual((self.task.name, self.row["name"]), ("Ours", "Ours"), "the same thing on both sides: Community counts")

    def test_nothing_goes_round_in_circles(self):
        """The other Odoo stores a text in its own way."""
        put = self.there.put

        def tidying(model, number, **values):
            put(model, number, **{**values, **({"description": f"<div>{values['description']}</div>"} if values.get("description") else {})})

        self.there.put = tidying
        self.task.description = "<p>Use the soft hose</p>"
        self.run_queue()
        self.assertEqual(self.row["description"], "<div><p>Use the soft hose</p></div>")
        self.there.written()
        self.arrive("task", self.number_of_task)
        self.assertEqual((self.there.written(), self.compare()), ([], 0))
        self.assertEqual(self.task.description, "<p>Use the soft hose</p>")

    def test_a_new_task_here_is_made_there_once(self):
        task = self.tasks.with_user(self.dana).create({"name": "Buy labels", "project_id": self.project.id, "user_ids": []})
        self.there.breaks = ("project.task", "create")
        self.run_queue(fine=False)
        self.assertFalse(task.bridge_number)
        waiting = self.jobs.search([("state", "=", "waiting")])
        self.assertEqual((len(waiting), waiting.tries), (1, 1), "it is tried again later")
        self.run_again(waiting)
        made = [row for row in self.there.rows["project.task"].values() if row["name"] == "Buy labels"]
        self.assertEqual((len(made), self.theirs(task)["user_ids"], self.theirs(task)["create_uid"]), (1, [], ME))
        self.assertEqual(self.arrive("task", task.bridge_number), ["Buy labels. No change"])
        self.assertEqual(self.tasks.search_count([("name", "=", "Buy labels")]), 1)

    def test_an_answer_gets_lost(self):
        """It was written, but how it looks now can't be read. That is no reason to forget that we wrote it."""
        with patch.object(self.registry["project.task"], "_bridge_there", side_effect=EnterpriseError("No answer")):
            self.task.priority = "1"
            self.run_queue()
        self.task.priority = "0"  # changed back right away
        self.run_queue()
        self.assertEqual((self.task.priority, self.row["priority"], self.compare()), ("0", "0", 0))

    def test_a_webhook_can_be_faster_than_the_number(self):
        task = self.tasks.create({"name": "Buy labels", "project_id": self.project.id, "user_ids": []})
        there = self.make_there("Buy labels", create_uid=ME)
        self.there.rows["project.task"][there]["create_uid"] = ME
        self.assertIn("on the way", self.tasks.with_context(from_bridge=True)._bridge_in(there))
        self.run_queue()
        self.assertEqual(task.bridge_number, there)

    def test_a_subtask_brings_its_parent(self):
        parent = self.tasks.create({"name": "Greenhouse", "project_id": self.project.id, "user_ids": []})
        child = self.tasks.create({"name": "Benches", "parent_id": parent.id, "project_id": self.project.id, "user_ids": []})
        self.jobs.search([("number", "=", parent.id)]).unlink()
        self.run_queue()
        self.assertEqual(self.theirs(child)["parent_id"], parent.bridge_number)
        above = self.make_there("Yard")
        below = self.make_there("Sweep", parent_id=above)
        self.arrive("task", below)
        self.assertEqual(self.ours(below).parent_id, self.ours(above))
        self.assertEqual(self.compare(), 0)

    def test_deleted_there_is_archived_here(self):
        self.there.hidden.add(self.number_of_task)
        self.jobs._add_work("in", "task", self.number_of_task)
        self.run_queue(fine=False)
        self.assertTrue(self.task.active, "hidden is not deleted")
        self.jobs.search([]).unlink()
        self.there.hidden.clear()
        del self.there.rows["project.task"][self.number_of_task]
        self.arrive("task", self.number_of_task)
        self.assertEqual((self.task.active, self.task.bridge_number), (False, 0))
        self.task.active = True
        self.run_queue()
        self.assertEqual(self.theirs(self.task)["name"], "Water the seedlings", "taken out of the archive, it is made there again")

    def test_deleted_here_is_archived_there(self):
        self.task.unlink()
        self.run_queue()
        self.assertEqual((self.row["active"], self.compare()), (False, 0))

    def test_archived_travels_both_ways(self):
        self.task.active = False
        self.run_queue()
        self.assertFalse(self.row["active"])
        self.there.put("project.task", self.number_of_task, active=True)
        self.arrive("task", self.number_of_task)
        self.assertTrue(self.task.active)

    def test_moved_to_another_project_there_and_back(self):
        office = self.there.make("project.project", name="Office only")
        self.there.put("project.task", self.number_of_task, project_id=office, name="Secret now")
        self.arrive("task", self.number_of_task)
        self.assertEqual((self.task.active, self.task.name), (False, "Water the seedlings"))
        self.assertEqual((self.compare(), self.row["active"]), (0, True), "that it is put away here is nothing to tell Enterprise")
        self.there.put("project.task", self.number_of_task, project_id=self.number)
        self.arrive("task", self.number_of_task)
        self.assertEqual((self.task.active, self.task.name), (True, "Secret now"))

    def test_moved_out_of_the_linked_project_here(self):
        own = self.projects.create({"name": "Only ours"})
        self.task.project_id = own
        self.run_queue()
        self.assertEqual((self.row["active"], self.task.bridge_number, self.task.active), (False, 0, True))
        self.task.name = "Nobody's business"
        self.assertFalse(self.jobs.search([("state", "=", "waiting")]))

    def test_what_never_travels(self):
        self.tasks.with_user(self.dana).create({"name": "Private", "user_ids": [(4, self.dana.id)]})
        self.tasks.create({"name": "Template", "project_id": self.project.id, "is_template": True})
        self.task.with_user(self.dana).sudo(False).write({"user_ids": [(4, self.dana.id)]})
        self.run_queue()
        self.task.with_user(self.dana).personal_stage_type_id = self.env["project.task.type"].search([("user_id", "=", self.dana.id)], limit=1)
        self.assertFalse(self.jobs.search([("state", "=", "waiting")]), "in which of their own columns people keep a task is their business")
        self.assertFalse({"Private", "Template"} & {row["name"] for row in self.there.rows["project.task"].values()})

    # ------------------------------------------------------------ repeating tasks
    def test_the_next_one_is_made_where_it_repeats(self):
        """Set to repeat over there. Ticked off here, Odoo makes the next one there, in the name of the bridge user."""
        self.there.put("project.task", self.number_of_task, recurring_task=True)
        self.arrive("task", self.number_of_task)
        self.assertEqual((self.task.bridge_repeats, self.task.recurring_task), (True, False))
        with self.assertRaises(UserError):
            self.task.write({"recurring_task": True})
        self.task.state = "1_done"
        self.run_queue()
        self.assertEqual(self.tasks.search_count([("name", "=", "Water the seedlings")]), 1, "none is made here")
        following = self.make_there("Water the seedlings", create_uid=ME, recurring_task=True, date_deadline="2030-05-02 16:00:00")
        self.there.rows["project.task"][following]["create_uid"] = ME
        self.arrive("task", following)
        self.assertEqual(str(self.ours(following).date_deadline), "2030-05-02 16:00:00")

    def test_a_task_that_repeats_here(self):
        self.task.write({"recurring_task": True, "repeat_interval": 1, "repeat_unit": "day", "repeat_type": "forever"})
        self.run_queue()
        self.assertFalse(self.row["recurring_task"], "that it repeats is not sent: only one side makes the next one")
        self.there.put("project.task", self.number_of_task, state="1_done")
        self.arrive("task", self.number_of_task)
        both = self.tasks.search([("name", "=", "Water the seedlings")], order="id")
        self.assertEqual((len(both), both[0].state, both[1].state), (2, "1_done", "01_in_progress"))
        self.assertEqual(self.theirs(both[1])["name"], "Water the seedlings", "and the next one is made there")
        self.there.put("project.task", both[1].bridge_number, recurring_task=True)  # now somebody sets it to repeat there as well
        self.arrive("task", both[1].bridge_number)
        self.assertFalse(both[1].recurring_task, "one side has to stop, and that is ours")

    # ------------------------------------------------------------ start and comparison
    def test_planned_start(self):
        self.assertNotIn("start", self.task.bridge_agreed["there"], "without planning there, the start stays here")
        self.there.planning = True
        for row in self.there.rows["project.task"].values():
            row["planned_date_begin"] = False
        self.there.put("project.task", self.number_of_task, planned_date_begin="2030-04-30 08:00:00")
        self.assertEqual(self.compare(), 1, "found out by the comparison")
        self.run_queue()
        self.assertEqual(str(self.task.timebar_start), "2030-04-30 08:00:00")
        self.task.write({"timebar_start": "2030-05-03 08:00:00", "date_deadline": "2030-05-04 16:00:00"})
        self.run_queue()
        self.assertEqual((self.row["planned_date_begin"], self.row["date_deadline"]), ("2030-05-03 08:00:00", "2030-05-04 16:00:00"))

    def test_the_comparison_finds_what_got_lost(self):
        self.assertEqual(self.compare(), 0)
        self.there.put("project.task", self.number_of_task, name="Lost there")
        new = self.make_there("New there", user_ids=[ALEX, DANA])
        with_nobody_told = self.tasks.with_context(from_bridge=True)
        with_nobody_told.browse(self.task.id).priority = "1"
        own = self.tasks.create({"name": "New here", "project_id": self.project.id, "user_ids": []})
        self.jobs.search([]).unlink()
        self.assertEqual(self.compare(), 3)
        self.assertEqual((self.compare(), self.jobs.search_count([])), (3, 3), "asked twice, queued once")
        self.run_queue()
        self.assertEqual((self.task.name, self.row["priority"], self.ours(new).user_ids, self.theirs(own)["name"]), ("Lost there", "1", self.dana, "New here"))
        self.assertEqual(self.compare(), 0)

    def test_many_missing_at_once_are_kept(self):
        numbers = [self.make_there(f"Row {row}") for row in range(25)]
        self.compare()
        self.run_queue()
        self.there.hidden.update(numbers)
        for _again in range(2):
            self.compare()
        self.run_queue(fine=False)
        self.assertEqual(self.tasks.search_count([("name", "=like", "Row %")]), 25)
        self.assertEqual(self.jobs.search_count([("state", "=", "failed")]), 1, "one line says it, not one every hour")
