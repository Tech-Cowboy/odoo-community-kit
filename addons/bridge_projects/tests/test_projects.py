from inspect import signature
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import tagged

from ..models import compare
from .common import ALEX, DANA, Case


@tagged("post_install", "-at_install")
class TestProjects(Case):

    def test_other_programs_are_not_disturbed(self):
        """Odoo's API passes arguments by their names. So where we step in, they have to be called what Odoo calls them."""
        for model in ("project.project", "project.task", "project.task.type"):
            self.assertEqual(list(signature(self.env[model].write).parameters), ["vals"])
            self.assertEqual(list(signature(self.env[model].create).parameters), ["vals_list"])

    def test_only_with_the_tag(self):
        office = self.there.make("project.project", name="Office only")
        secret = self.make_there("Secret", project_id=office)
        self.assertEqual(self.arrive("project", office), ["Without the tag. Nothing to do"])
        self.assertEqual(self.arrive("task", secret), ["Not in a linked project. Nothing to do"])
        self.assertFalse(self.projects.search([("bridge_number", "=", office)]) or self.ours(secret))

    def test_a_project_comes_with_everything(self):
        part = self.make_there("Clean the benches", parent_id=self.there.last + 2)  # a subtask with a lower number than its parent
        whole = self.make_there("Greenhouse", stage_id=self.stages["Doing"], date_deadline="2030-05-01 16:00:00", description="<p>All four</p>", priority="1")
        self.make_there("Finished long ago", state="1_done", write_date="2001-01-01 00:00:00")
        self.make_there("Put away", active=False)
        project = self.link()
        self.assertEqual([(stage.name, stage.fold, stage.user_id.id) for stage in project.type_ids], [
            ("To do", False, False), ("Doing", False, False), ("Done", True, False)])
        self.assertEqual(set(self.tasks.search([("project_id", "=", project.id)]).mapped("name")), {"Clean the benches", "Greenhouse"})
        task = self.ours(whole)
        self.assertEqual((task.stage_id.name, str(task.date_deadline), task.priority), ("Doing", "2030-05-01 16:00:00", "1"))
        self.assertIn("All four", task.description)
        self.assertEqual(self.ours(part).parent_id, task)
        self.assertFalse(self.there.written(), "reading a project changes nothing over there")
        self.assertEqual(self.compare(), 0, "and both sides match")

    def test_a_big_project_comes_in_portions(self):
        """Odoo stops what takes longer than two minutes. So a big project comes bit by bit, and every bit is kept."""
        beds = [self.make_there(f"Bed {row}", tag_ids=[self.there.make("project.tags", name="Owen Pryce")] if row == 4 else []) for row in range(5)]
        self.there.put("project.task", beds[0], parent_id=beds[4])
        self.there.make("mail.message", res_id=beds[4], body="<p>Mind the roots</p>", author_id=1021, message_id="<roots@there>")
        with patch.object(compare, "PORTION", 2):
            self.jobs._add_work("in", "project", self.number)
            self.jobs.search([("state", "=", "waiting")])._run()
            project = self.projects.search([("bridge_number", "=", self.number)])
            self.assertEqual(self.tasks.search_count([("project_id", "=", project.id)]), 2)
            waiting = self.jobs.search([("state", "=", "waiting")])
            self.assertEqual((len(waiting), self.compare()), (1, 1))
            self.assertEqual(self.jobs.search([("state", "=", "waiting")]), waiting, "the rest is on its way already")
            self.assertEqual(self.run_queue(), ["Spring opening. 1 more tasks are on their way", "Spring opening. 5 tasks are here"])
        self.assertEqual(self.ours(beds[0]).parent_id, self.ours(beds[4]))
        self.assertIn("Mind the roots", str(self.ours(beds[4]).message_ids.mapped("body")))
        told = [("message_type", "=", "user_notification"), ("model", "=", "project.task"), ("res_id", "in", [self.ours(bed).id for bed in beds])]
        self.assertFalse(self.env["mail.message"].search(told), "nobody gets an email about it")
        self.assertEqual((self.compare(), self.there.written()), (0, []))

    def test_who_may_see_it(self):
        self.there.put("project.project", self.number, privacy_visibility="followers", user_id=ALEX, allowed_internal_user_ids=[ALEX, DANA])
        project = self.link()
        self.assertEqual((project.privacy_visibility, project.allowed_internal_user_ids, project.user_id.id), ("followers", self.dana, False))
        for other in ("portal", "employees"):
            number = self.there.make("project.project", name="For all", tag_ids=[self.crew], privacy_visibility=other, user_id=DANA)
            self.arrive("project", number)
            project = self.projects.search([("bridge_number", "=", number)])
            self.assertEqual((project.privacy_visibility, project.user_id), ("employees", self.dana), "never for customers")

    def test_the_tag_comes_off_and_on(self):
        task = self.make_there("Order pots")
        project = self.link()
        self.there.put("project.project", self.number, tag_ids=[])
        self.arrive("project", self.number)
        self.assertEqual((project.bridge_linked, project.active, self.ours(task).active), (False, True, True), "everything stays")
        self.ours(task).name = "Order 200 pots"
        self.assertFalse(self.jobs.search([("state", "=", "waiting")]))
        self.there.put("project.task", task, priority="1")
        self.arrive("task", task)
        self.assertEqual((self.ours(task).priority, self.there.rows["project.task"][task]["name"]), ("0", "Order pots"), "but nothing goes back and forth")
        own = self.tasks.create({"name": "Made in between", "project_id": project.id, "user_ids": []})

        self.there.put("project.project", self.number, tag_ids=[self.crew])
        self.arrive("project", self.number)
        self.assertEqual(self.projects.search_count([("name", "=", "Spring opening")]), 1, "the same project, not a second one")
        self.assertEqual((self.ours(task).priority, self.there.rows["project.task"][task]["name"]), ("1", "Order 200 pots"), "both changes are kept")
        self.assertEqual(self.theirs(own)["name"], "Made in between")

    def test_a_project_changes_on_both_sides(self):
        project = self.link()
        project.write({"name": "Spring opening 2027"})
        self.there.put("project.project", self.number, date_start="2027-02-01", date="2027-03-01")
        self.run_queue()
        row = self.there.rows["project.project"][self.number]
        self.assertEqual((row["name"], str(project.date_start), str(project.date)), ("Spring opening 2027", "2027-02-01", "2027-03-01"))
        self.there.written()
        self.arrive("project", self.number)
        self.assertFalse(self.there.written(), "our own change comes back as a webhook, and that is the end of it")

    def test_deleted_or_just_hidden(self):
        project = self.link()
        self.there.hidden.add(self.number)
        self.jobs._add_work("in", "project", self.number)
        self.run_queue(fine=False)
        self.assertTrue(project.active and project.bridge_linked, "the bridge user may not see it any more: nothing is put away")
        self.there.hidden.clear()
        del self.there.rows["project.project"][self.number]
        self.arrive("project", self.number)
        self.assertEqual((project.active, project.bridge_linked, project.bridge_number), (False, False, 0))

    def test_a_linked_project_is_not_deleted_here(self):
        with self.assertRaises(UserError):
            self.link().unlink()

    def test_stages(self):
        project = self.link()
        self.there.put("project.task.type", self.stages["Doing"], name="In the works", sequence=5)
        new = self.there.make("project.task.type", name="Waiting for parts", sequence=1, project_ids=[self.number])
        self.there.make("project.task.type", name="Somebody's own", user_id=ALEX, project_ids=[])
        self.assertEqual(self.compare(), 1)
        self.run_queue()
        self.assertEqual(project.type_ids.sorted("sequence").mapped("name"), ["To do", "Waiting for parts", "Done", "In the works"])
        self.there.put("project.task.type", new, project_ids=[])
        self.arrive("project", self.number)
        self.assertNotIn("Waiting for parts", project.type_ids.mapped("name"))
        # one that is made here is made there, as soon as something is in it
        stage = self.env["project.task.type"].create({"name": "Outside", "project_ids": [(4, project.id)], "user_id": False, "sequence": 9})
        task = self.tasks.create({"name": "Sweep the yard", "project_id": project.id, "stage_id": stage.id, "user_ids": []})
        self.run_queue()
        there = self.there.rows["project.task.type"][self.theirs(task)["stage_id"]]
        self.assertEqual((there["name"], there["project_ids"]), ("Outside", [self.number]))
        self.assertEqual(self.compare(), 0)
