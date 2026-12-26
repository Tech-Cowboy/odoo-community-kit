from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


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
