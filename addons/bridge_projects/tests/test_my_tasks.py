from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import Case


@tagged("post_install", "-at_install")
class TestMyTasks(Case):
    """Owen has no rights in Project at all. His own work he can still tick off."""

    def setUp(self):
        super().setUp()
        self.link()
        self.project = self.projects.search([("bridge_number", "=", self.number)])
        self.stage = {stage.name: stage for stage in self.project.type_ids}
        self.task = self.tasks.create({
            "name": "Water the seedlings", "project_id": self.project.id, "stage_id": self.stage["Doing"].id,
            "user_ids": [(6, 0, (self.owen + self.dana).ids)]})
        self.other = self.tasks.create({"name": "Not his", "project_id": self.project.id, "user_ids": [(6, 0, self.lena.ids)]})
        self.run_queue()
        self.his = self.tasks.with_user(self.owen)

    def test_only_what_is_mine(self):
        own = self.his.create({"name": "Call mom", "user_ids": [(4, self.owen.id)]})
        rows = self.his.my_tasks()["open"]
        mine = [row for row in rows if row["id"] in (self.task + self.other + own).ids]
        self.assertEqual({row["name"] for row in mine}, {"Water the seedlings", "Call mom"})
        row = next(row for row in mine if row["id"] == self.task.id)
        self.assertEqual((row["project"], row["others"], row["done"], row["notes"]), ("Spring opening", "Dana Whitlock", False, 0))
        self.task.with_user(self.dana).message_post(body="Hose is by the door", message_type="comment", subtype_xmlid="mail.mt_note")
        self.assertEqual(self.his.browse(self.task.id)._my_rows()[0]["notes"], 1)
        for method, *values in (("my_details",), ("my_tick", True), ("my_note", "Hello")):
            with self.assertRaises(AccessError):
                getattr(self.his.browse(self.other.id), method)(*values)
        self.assertEqual(self.other.state, "01_in_progress")

    def test_tick_and_take_back(self):
        self.task.write({"state": "02_changes_requested"})
        self.assertTrue(self.his.browse(self.task.id).my_tick(True)["done"])
        self.assertEqual((self.task.state, self.task.stage_id), ("1_done", self.stage["Done"]))
        self.run_queue()
        self.assertEqual((self.theirs(self.task)["state"], self.theirs(self.task)["stage_id"]), ("1_done", self.stages["Done"]))
        self.assertIn(self.task.id, [row["id"] for row in self.his.my_tasks()["done"]])
        self.his.browse(self.task.id).my_tick(True)  # a second tap that wants the same changes nothing
        self.assertEqual(self.task.before_done["state"], "02_changes_requested")
        self.assertFalse(self.his.browse(self.task.id).my_tick(False)["done"])
        self.assertEqual((self.task.state, self.task.stage_id), ("02_changes_requested", self.stage["Doing"]), "back to where it was")
        self.run_queue()
        self.assertEqual((self.theirs(self.task)["state"], self.theirs(self.task)["stage_id"]), ("02_changes_requested", self.stages["Doing"]))
        said = [(row["email_from"], row["body"]) for row in self.there.rows["mail.message"].values()]
        self.assertEqual(said, [("Owen Pryce", "<p>Done</p>"), ("Owen Pryce", "<p>Not done after all</p>")], "over there it says who it was")

    def test_the_stage_is_a_choice(self):
        self.env["ir.config_parameter"].set_str("bridge_projects.done", "")
        self.his.browse(self.task.id).my_tick(True)
        self.assertEqual((self.task.state, self.task.stage_id), ("1_done", self.stage["Doing"]))
        self.env["ir.config_parameter"].set_str("bridge_projects.done", "done ")
        self.his.browse(self.task.id).my_tick(False)
        self.his.browse(self.task.id).my_tick(True)
        self.assertEqual(self.task.stage_id, self.stage["Done"], "upper and lower case don't matter")

    def test_finished_by_somebody_else(self):
        self.there.put("project.task", self.task.bridge_number, state="1_done")
        self.arrive("task", self.task.bridge_number)
        self.assertNotIn(self.task.id, [row["id"] for row in self.his.my_tasks()["open"]])
        self.his.browse(self.task.id).my_tick(False)
        self.assertEqual((self.task.state, self.task.stage_id), ("01_in_progress", self.stage["Doing"]), "nothing noted from before, so just open again")

    def test_a_note_from_the_page(self):
        details = self.his.browse(self.task.id).my_note("  Hose is <broken>  ")
        self.assertEqual([(note["who"], str(note["text"]), note["mine"]) for note in details["notes"]], [("Owen Pryce", "<p>Hose is &lt;broken&gt;</p>", True)])
        self.assertEqual(len(self.his.browse(self.task.id).my_note("   ")["notes"]), 1)
        self.assertEqual(self.his.browse(self.task.id)._my_rows()[0]["notes"], 0, "his own is no news to him")
        self.run_queue()
        self.assertEqual([row["email_from"] for row in self.there.rows["mail.message"].values()], ["Owen Pryce"])

    def test_times_travel_as_they_are(self):
        """Six in the evening of May 1 in Honolulu is May 2 in the calendar of a company on UTC.

        The page gets the time, and sorts it by the day it is for Owen."""
        self.owen.tz, self.env.company.partner_id.tz = "Pacific/Honolulu", "UTC"
        self.there.put("project.task", self.task.bridge_number, date_deadline="2030-05-02 04:00:00")
        self.arrive("task", self.task.bridge_number)
        row = next(row for row in self.his.my_tasks()["open"] if row["id"] == self.task.id)
        self.assertEqual(row["deadline"], "2030-05-02 04:00:00")
        self.assertEqual(fields.Datetime.context_timestamp(self.task.with_user(self.owen), self.task.date_deadline).day, 1)
        self.task.date_deadline += timedelta(hours=1)
        self.run_queue()
        self.assertEqual(self.theirs(self.task)["date_deadline"], "2030-05-02 05:00:00")

    def test_start_page(self):
        """One tick on the user, and they land on their list. Without the tick, any other start page stays."""
        page = self.env.ref("bridge_projects.action_my_tasks")
        self.assertFalse(self.owen.starts_on_tasks)
        self.owen.starts_on_tasks = True
        self.assertEqual(self.owen.action_id.id, page.id)
        self.owen.starts_on_tasks = False
        self.assertFalse(self.owen.action_id)
        other = self.env.ref("project.open_view_project_all").id
        self.owen.write({"action_id": other})
        self.owen.starts_on_tasks = False
        self.assertEqual(self.owen.action_id.id, other)
