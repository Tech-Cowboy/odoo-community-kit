from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.web_timebar.tests.common import check_ends


@tagged("post_install", "-at_install")
class TestTimebar(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ann = new_test_user(cls.env, "timebar_ann", groups="base.group_user,project.group_project_user")
        cls.idle = new_test_user(cls.env, "timebar_idle", groups="base.group_user")
        cls.project = cls.env["project.project"].create({"name": "Greenhouse", "privacy_visibility": "employees"})
        cls.task = cls.env["project.task"].create({
            "name": "Order glass", "project_id": cls.project.id, "user_ids": [(6, 0, cls.ann.ids)],
            "timebar_start": "2027-03-01 08:00:00", "date_deadline": "2027-03-04 16:00:00"})

    def read(self, model, rows, **more):
        return self.env[model].timebar_read([], rows, {"display_name": {}}, "2027-03-01 00:00:00", "2027-04-01 00:00:00", **more)

    def test_rows(self):
        found = self.read("project.task", ["user_ids"], empty_rows=True)
        row = next(row for row in found["records"] if row["id"] == self.task.id)
        self.assertEqual(row["__keys"], [[self.ann.id]])
        self.assertIn(self.idle.id, [group["id"] for group in found["groups"][0]], "people without tasks have a row too")

    def test_two_levels(self):
        row = next(row for row in self.read("project.task", ["project_id", "user_ids"])["records"] if row["id"] == self.task.id)
        self.assertEqual(row["__keys"], [[self.project.id], [self.ann.id]])

    def test_projects(self):
        extras = self.read("project.project", ["id"], empty_rows=True)["extras"]
        self.assertIn("1 open task", [extra["name"] for extra in extras if extra["key"] == self.project.id])

    def test_start(self):
        with self.assertRaises(ValidationError):
            self.task.timebar_start = "2027-03-09 08:00:00"
        self.task.date_deadline = False
        self.assertFalse(self.task.timebar_start)

    def test_rights(self):
        """Somebody sees only what they may read."""
        self.project.privacy_visibility = "followers"
        bob = new_test_user(self.env, "timebar_bob", groups="base.group_user,project.group_project_user")
        ids = [row["id"] for row in self.env["project.task"].with_user(bob).timebar_read([], ["user_ids"], {}, "2027-03-01", "2027-04-01")["records"]]
        self.assertNotIn(self.task.id, ids)

    def test_ends(self):
        """What nobody pulled stays. Odoo empties both dates of a project when one is missing, and ours the start of a task without a deadline."""
        check_ends(self, self.task, "timebar_start", "date_deadline", "2027-02-26 08:00:00", "2027-03-06 16:00:00")
        self.project.write({"date_start": "2027-03-02", "date": "2027-05-28"})
        check_ends(self, self.project, "date_start", "date", "2027-02-22", "2027-06-11")
        later = self.env["project.task"].create({"name": "Only a deadline", "project_id": self.project.id, "date_deadline": "2027-03-04 16:00:00"})
        check_ends(self, later, "timebar_start", "date_deadline", "2027-03-01 08:00:00", "2027-03-06 16:00:00")

    def test_a_project_says_when_it_is(self):
        """Its dates are in another part of the year. The page needs them, or it would take the project for one without dates."""
        self.project.write({"date_start": "2026-03-02", "date": "2026-05-29"})
        new = self.env["project.project"].create({"name": "Autumn catalog"})
        rows = {row["id"]: row["when"] for row in self.read("project.project", ["id"], empty_rows=True, ends=["date_start", "date"])["groups"][0]}
        self.assertEqual([str(day) for day in rows[self.project.id]], ["2026-03-02", "2026-05-29"])
        self.assertEqual(rows[new.id], [False, False])

    def test_dates_are_given_only_once(self):
        """Somebody else was quicker: their dates stay."""
        ends, values = ["date_start", "date"], {"date_start": "2027-04-05", "date": "2027-04-11"}
        before = self.project.timebar_change(values, empty=ends)
        self.assertEqual(before, {"date_start": False, "date": False})
        with self.assertRaises(UserError):
            self.project.timebar_change({"date_start": "2027-06-07", "date": "2027-06-13"}, empty=ends)
        self.assertEqual(str(self.project.date_start), "2027-04-05")
        self.project.write(before)
        self.assertFalse(self.project.date_start or self.project.date)

    def test_comes_off_cleanly(self):
        """Odoo's own pages are as they were before."""
        pages = {
            "action_view_all_task": "list,kanban,form,calendar,activity,pivot,graph", "action_view_my_task": "kanban,list,form,calendar,activity,pivot,graph",
            "act_project_project_2_project_task_all": "kanban,list,form,calendar,pivot,graph,activity", "open_view_project_all": "kanban,list,form",
            "open_view_project_all_group_stage": "kanban,list,form,calendar,activity"}
        for name in pages:
            self.assertIn("timebar", self.env.ref(f"project.{name}").view_mode, name)
        self.env["ir.ui.view"].search([("type", "=", "timebar"), ("model", "in", ["project.task", "project.project"])]).unlink()
        for name, modes in pages.items():
            self.assertEqual(self.env.ref(f"project.{name}").view_mode, modes, name)
