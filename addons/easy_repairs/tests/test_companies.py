"""Two companies in one Odoo. Each has its own machines, team and managers. Gus works for both."""
from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestCompanies(Nursery):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.here, cls.there = cls.env.company, cls.env["res.company"].create({"name": "Cedar Street Nursery"})
        cls.bea, cls.bill, cls.gus = (
            new_test_user(cls.env, f"{name}@cedarstreet.example", groups, name=f"{name.title()} Test", company_id=companies[0].id, company_ids=[Command.set([company.id for company in companies])])
            for name, groups, companies in [
                ("bea", "base.group_user,maintenance.group_equipment_manager", [cls.there]), ("bill", "base.group_user", [cls.there]), ("gus", "base.group_user", [cls.here, cls.there]),
            ])
        cls.env["maintenance.team"].search([("company_id", "=", False)]).active = False
        cls.mower = cls.env["maintenance.equipment"].create({
            "name": "Mower", "place": "Shed", "company_id": cls.there.id, "maintenance_team_id": False, "category_id": False, "technician_user_id": False,
        })

    def test_managers_of_this_company(self):
        """What can't wait here is not the business of somebody who only works there."""
        request = self.report(urgent=True)
        self.assertEqual((self.heard(self.dana, request), self.heard(self.bea, request)), (["Can't wait: Water drips"], []))
        self.assertNotIn(self.bea, request.told_ids)
        there = self.report(who=self.bill, thing=self.mower, urgent=True)
        self.assertEqual((self.heard(self.dana, there), self.heard(self.bea, there)), ([], ["Can't wait: Water drips"]))

    def test_no_team_yet(self):
        """Odoo only makes a team for the first company. In the other one people can report all the same, and the managers hear about it."""
        self.assertFalse(self.env["maintenance.team"].search([("company_id", "=", self.there.id)]))
        request = self.report(who=self.bill, thing=self.env["maintenance.equipment"], about="Door 3")
        team = request.maintenance_team_id
        self.assertEqual((request.company_id, team.company_id, team.member_ids.ids), (self.there, self.there, []))
        self.assertEqual((self.heard(self.bea, request), self.heard(self.dana, request)), (["To repair: Water drips"], []))
        self.assertEqual(self.report(who=self.bill, thing=self.mower).maintenance_team_id, team, "and there is only one")

    def test_a_team_for_all_companies(self):
        everywhere = self.env["maintenance.team"].create({"name": "Everywhere", "company_id": False})
        self.assertEqual(self.report(who=self.bill, thing=self.mower).maintenance_team_id, everywhere)
        self.assertNotEqual(self.report(thing=self.env["maintenance.equipment"], about="Door 3").maintenance_team_id, everywhere, "their own goes first")

    def test_scanned_in_the_other_company(self):
        """Gus stands in front of a machine there, and at the top of the screen only the company here is ticked."""
        page = self.env["maintenance.request"].with_user(self.gus).with_context(allowed_company_ids=self.here.ids)
        self.assertEqual(page.easy_page(thing=self.mower.id)["thing"]["name"], "Mower")
        self.assertEqual([thing["id"] for thing in page.easy_things("mower shed")], self.mower.ids)
        request = self.env["maintenance.request"].browse(page.easy_report("Blade is loose", thing=self.mower.id)["id"])
        self.assertEqual((request.equipment_id, request.company_id, request.maintenance_team_id.company_id), (self.mower, self.there, self.there))

    def test_a_company_that_is_closed(self):
        """Bea still belongs to a company that was archived. Her page looks as before, also when Odoo is asked for what is archived."""
        closed = self.env["res.company"].create({"name": "Elm Street Nursery"})
        self.bea.company_ids += closed
        closed.active = False
        page = self.env["maintenance.request"].with_user(self.bea).with_context(allowed_company_ids=self.there.ids, active_test=False)
        self.assertEqual(page.easy_page(thing=self.mower.id)["thing"]["name"], "Mower")
        self.assertEqual([thing["id"] for thing in page.easy_things("mower shed")], self.mower.ids)

    def test_nobody_elses_machine(self):
        """Lena only works here. What stands there is not on her list, and she can't print its label by adding its number to one of ours."""
        page = self.env["maintenance.request"].with_user(self.lena)
        self.assertEqual((page.easy_page(thing=self.mower.id)["thing"], page.easy_things("mower")), ({"id": False}, []))
        request = self.report(thing=self.mower, about="A mower")
        self.assertEqual((request.equipment_id.ids, request.about, request.company_id), ([], "A mower", self.here))
        report = self.env["ir.actions.report"].with_user(self.lena)
        self.assertIn("Irrigation pump", report._render_qweb_html("easy_repairs.labels", self.pump.ids)[0].decode())
        with self.assertRaises(AccessError):
            report._render_qweb_html("easy_repairs.labels", (self.pump | self.mower).ids)
