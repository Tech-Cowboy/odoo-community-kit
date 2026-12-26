from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestGuard(TransactionCase):
    """The bridge reads and changes with its key whatever has the number that stands at a record. So no person may choose that number."""

    def test_nobody_writes_what_belongs_to_the_bridge(self):
        """For every bridge package that is installed, and not even an administrator."""
        found, admin = [], self.env.ref("base.user_admin")
        for name in self.env.registry:
            model = self.env[name].with_user(admin)
            for field in model._fields.values() if model._auto and not model._transient else ():
                if field.name.startswith("bridge_") and field.store:
                    found.append(str(field))
                    with self.subTest(field=str(field)):
                        self.assertFalse(model.has_field_access(field, "write"))
        self.assertIn("hr.employee.bridge_contact", found)

    def test_a_job_stays_what_it_is(self):
        job = self.env["staff.bridge.job"].create({"direction": "in", "kind": "comparison", "contact": 0, "state": "failed", "tries": 8})
        manager = new_test_user(self.env, "manager", "hr.group_hr_manager")
        for name, value in {"direction": "out", "kind": "contact", "contact": 7, "number": 7}.items():
            with self.subTest(field=name), self.assertRaises(AccessError):
                job.with_user(manager).write({name: value})
        job.with_user(manager).action_try_again()
        self.assertEqual((job.state, job.tries), ("waiting", 0))
