from datetime import timedelta

from odoo.exceptions import AccessError, UserError
from odoo.service.model import call_kw
from odoo.tests import tagged

from ..practice import standin
from .common import PracticeCase


@tagged("post_install", "-at_install")
class TestPeople(PracticeCase):
    def setUp(self):
        super().setUp()
        self.connect()

    def people(self):
        self.env["gusto.person"].action_refresh()
        return {person.name: person for person in self.env["gusto.person"].with_context(active_test=False).search([("company_id", "=", self.company.id)])}

    def test_who_is_who(self):
        people = self.people()
        self.assertEqual({name: (one.how, one.employee_id.name) for name, one in people.items()}, {
            "Dana Whitlock": ("email", "Dana Whitlock"), "Owen Pryce": ("email", "Owen Pryce"), "Priya Nand": ("email", "Priya Nand"),
            "Lena Marsh": ("name", "Lena Marsh"), "Theodore Banks": ("open", False), "Marcus Bell": ("open", False)})
        self.assertEqual((people["Dana Whitlock"].hourly, people["Priya Nand"].jobs), (False, 2))
        self.assertEqual(self.env["gusto.person"].search([]).mapped("matched")[:3], [False, False, True], "Whoever needs a look comes first")

    def test_the_button_above_the_list(self):
        """Pressed the way the browser does it: with the selected lines, if there are any."""
        people = self.env["gusto.person"].with_user(self.manager)
        call_kw(people, "action_refresh", [[]], {})
        call_kw(people, "action_refresh", [people.search([], limit=2).ids], {})
        self.assertEqual(people.search_count([]), 6)
        self.company.write({"gusto_name": False})
        with self.assertRaisesRegex(UserError, "not connected"):
            call_kw(people, "action_refresh", [[]], {})

    def test_two_with_the_same_name(self):
        self.env["hr.employee"].sudo().create({"name": "lena  marsh", "company_id": self.company.id})
        self.env["gusto.person"].sudo().search([("name", "=", "Lena Marsh")]).unlink()  # so that she is new
        self.assertEqual(self.people()["Lena Marsh"].how, "open", "Somebody has to say which one")

    def test_what_a_person_chose_stays(self):
        people = {name: one.with_user(self.manager) for name, one in self.people().items()}
        people["Theodore Banks"].employee_id = self.theo
        people["Marcus Bell"].action_nobody()
        people["Lena Marsh"].employee_id = False
        people = self.people()
        self.assertEqual([(people[name].how, people[name].employee_id.name) for name in ("Theodore Banks", "Marcus Bell", "Lena Marsh")],
                         [("hand", "Theo Banks"), ("nobody", False), ("nobody", False)])

    def test_somebody_left(self):
        """Their last hours still have to be paid. So whoever was matched stays, after the others, and everybody who left before we came does not come."""
        self.people()
        self.practice.people.append(standin.person("Nora Vance", "nora.vance@mail.example", "Seasonal help"))
        for name in ("Owen Pryce", "Marcus Bell", "Nora Vance"):
            self.practice.left[standin.KEY(name)] = self.first - timedelta(days=100)
        people = self.people()
        self.assertEqual((people["Owen Pryce"].employee_id, people["Owen Pryce"].active, people["Owen Pryce"].pay), (self.owen, True, "By the hour, left there"))
        self.assertEqual(self.env["gusto.person"].search([]).mapped("name")[-1], "Owen Pryce")
        self.assertNotIn("Nora Vance", people)
        self.assertTrue(people["Marcus Bell"].active, "Nobody has said who he is yet, so he does not vanish while somebody is looking")
        self.env["gusto.person"]._refresh(self.company, set())
        self.assertFalse(people["Marcus Bell"].active, "Not matched, and not on the payroll that this is about")
        self.practice.people = [one for one in self.practice.people if one["first_name"] != "Owen"]
        self.assertFalse(self.people()["Owen Pryce"].active, "Gusto does not know him any more")

    def test_somebody_without_a_job(self):
        """In Gusto somebody can be in the list long before everything is filled in. Without a job, nobody knows if they get a salary."""
        next(one for one in self.practice.people if one["first_name"] == "Owen")["jobs"] = []
        self.assertEqual(self.people()["Owen Pryce"].pay, "No job there yet")
        self.work(self.owen, 1, 8)
        self.assertIn(["Owen Pryce", "8 h. Has no job there yet"], self.window(self.approved())._todo())

    def test_only_who_it_is_can_be_changed(self):
        person = self.people()["Owen Pryce"].with_user(self.manager)
        with self.assertRaises(AccessError):
            person.uuid = "somebody else"
        with self.assertRaises(AccessError):
            person.with_user(self.colleague).read(["name"])

    def test_nothing_private_is_kept(self):
        """The answers have a pay rate and a tax number in them. Neither may end up in the database."""
        self.people()
        self.approved_and_sent()
        self.env.flush_all()
        self.env.cr.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE'")
        found = []
        for (table,) in self.env.cr.fetchall():
            self.env.cr.execute(f"""SELECT count(*) FROM "{table}" AS one WHERE one::text LIKE '%%9876.54%%' OR one::text LIKE '%%00-9876543%%'""")
            found += [table] * bool(self.env.cr.fetchone()[0])
        self.assertFalse(found)

    def approved_and_sent(self):
        self.work(self.owen, 1, 8)
        self.window(self.approved()).action_send()
        self.assertEqual(self.there("Owen Pryce"), [8, 0, 0])
