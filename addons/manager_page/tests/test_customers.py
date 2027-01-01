from datetime import timedelta

from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import PAGE, ManagerCase


@tagged("post_install", "-at_install")
class TestApps(ManagerCase):
    def test_nobody_looks_after_what_isnt_installed(self):
        """An area is only there with one of its apps. Without any, the page says what to install, and not that somebody is done."""
        used, parts = self.env["manager.area"]._in_use(), self.env["manager.page"]._parts()
        added = {self.env["manager.area"]._of(part) for part in parts if part._original_module != "manager_page" and part._there()}  # by other modules
        apps = {"team": {"hr.leave", "hr.attendance", "week.shift", "staff.cost", "staff.paper"}, "customers": {"crm.lead"},
                "work": {"project.task", "maintenance.request"}, "orders": {"purchase.order"}}
        for area, models in apps.items():
            area = self.env.ref(f"manager_page.area_{area}")
            self.assertEqual(area in used, area in added or any(model in self.env for model in models), area.name)
        self.assertEqual(self.by("dana").show()["ready"], bool(used))


@tagged("post_install", "-at_install")
class TestCustomers(ManagerCase):
    def setUp(self):
        super().setUp()
        self.needs("crm.lead")
        self.users["lena"].group_ids += self.env.ref("sales_team.group_sale_salesman")
        self.lead = self.env["crm.lead"].create({
            "name": "Twelve big pots", "contact_name": "Rosa Field", "phone": "555-0142", "user_id": False, "description": "<p>We open <b>soon</b></p>"})
        self.today = self.by("dana").env["manager.part"]._today()

    def test_give_it_to_somebody(self):
        row = self.row("dana", "leads", self.lead)
        self.assertEqual((row["title"], row["text"], row["quote"]), ("Rosa Field", "Twelve big pots. 555-0142", "We open soon"))
        people = self.by("dana").people("manager.part.leads", self.lead.id)["people"]
        self.assertIn(self.users["lena"].id, [person["id"] for person in people])
        self.assertNotIn(self.users["owen"].id, [person["id"] for person in people], "Only whoever works with leads")
        self.assertTrue(people[0]["me"])
        with self.assertRaises(UserError):
            self.press("dana", "leads", self.lead, "give", self.users["owen"].id)
        answer = self.press("dana", "leads", self.lead, "give", self.users["lena"].id)
        self.assertEqual(self.lead.user_id, self.users["lena"])
        self.join("kim", PAGE, "sales_team.group_sale_salesman_all_leads")
        self.assertIn("Lena Test has it now", self.press("kim", "leads", self.lead, "take")["say"], "Kim is too late, and gets told")
        self.undo("dana", "leads", self.lead, "give", answer)
        self.assertFalse(self.lead.user_id)
        answer = self.press("dana", "leads", self.lead, "take")
        self.assertEqual(self.lead.user_id, self.users["dana"])
        self.undo("dana", "leads", self.lead, "take", answer)
        self.assertFalse(self.lead.user_id)

    def test_undo_brings_back_all_of_it(self):
        """Odoo moves a lead into the team of whoever gets it, and to a stage of that team. They are told, and follow it. All of that goes back."""
        ours, theirs = self.env["crm.team"].create([{"name": "Shop"}, {"name": "Gardens", "member_ids": [(6, 0, self.users["lena"].ids)]}])
        stage = self.env["crm.stage"].create({"name": "Asked in the shop", "team_ids": [(6, 0, ours.ids)], "sequence": 99})
        self.env["crm.stage"].create({"name": "To visit", "team_ids": [(6, 0, theirs.ids)], "sequence": -1})
        self.lead.write({"team_id": ours.id, "stage_id": stage.id})
        followers = self.lead.message_partner_ids
        for button, person in (("give", self.users["lena"]), ("take", self.users["dana"])):
            with self.subTest(button):
                answer = self.press("dana", "leads", self.lead, button, person.id)
                self.assertEqual(self.lead.user_id, person)
                self.assertIn(person.partner_id, self.lead.message_partner_ids)
                said = self.undo("dana", "leads", self.lead, button, answer)["say"]
                self.assertEqual((self.lead.user_id, self.lead.team_id, self.lead.stage_id), (self.env["res.users"], ours, stage))
                self.assertEqual(self.lead.message_partner_ids, followers)
                self.assertEqual("Lena Test got a message" in said, button == "give")
        self.assertIn("isn't yours after all", self.told(self.users["lena"], self.lead)[-1])
        self.assertFalse([text for text in self.told(self.users["dana"], self.lead) if "after all" in text], "Nobody writes to themselves")

    def test_undo_keeps_the_company(self):
        """With nobody on it and no team, Odoo empties the company of a lead. Then all companies would see it."""
        other = self.env["res.company"].create({"name": "The Second Nursery"})
        for who in ("dana", "lena"):
            self.users[who].company_ids += other
        self.companies += other
        self.lead.write({"company_id": other.id, "team_id": False})
        self.lead.company_id = other
        answer = self.press("dana", "leads", self.lead, "give", self.users["lena"].id)
        self.undo("dana", "leads", self.lead, "give", answer)
        self.assertEqual((self.lead.company_id, self.lead.user_id), (other, self.env["res.users"]))

    def test_somebody_who_only_sees_their_own(self):
        """They may take one that nobody has or give it away. After that it isn't theirs to see, so there is no Undo either."""
        self.join("kim", PAGE, "sales_team.group_sale_salesman")
        people = self.by("kim").people("manager.part.leads", self.lead.id)["people"]
        self.assertFalse([person for person in people if "lead" in person["text"]], "They can't count the leads of others, so there is no number")
        answer = self.press("kim", "leads", self.lead, "give", self.users["lena"].id)
        self.assertEqual(self.lead.user_id, self.users["lena"])
        self.assertNotIn("undo", answer)

    def test_won_and_lost_ones_dont_wait(self):
        self.lead.action_set_lost()
        self.assertTrue(self.press("dana", "leads", self.lead, "take")["gone"])

    def test_a_late_follow_up(self):
        self.lead.user_id = self.users["lena"]
        step = self.lead.activity_schedule(
            "mail.mail_activity_data_call", date_deadline=self.today - timedelta(days=2), summary="Call Rosa", user_id=self.users["lena"].id)
        row = self.row("dana", "follow_ups", step)
        self.assertEqual((row["title"], row["text"], row["late"]), ("Call Rosa", "Twelve big pots. Lena Test has it", "2 days late"))
        self.assertEqual(row["open"], ("crm.lead", self.lead.id), "A tap opens the lead, not the follow-up")
        answer = self.press("dana", "follow_ups", step, "tomorrow")
        self.assertEqual(step.date_deadline, self.today + timedelta(days=1))
        self.undo("dana", "follow_ups", step, "tomorrow", answer)
        self.assertEqual(step.date_deadline, self.today - timedelta(days=2))
        answer = self.press("dana", "follow_ups", step, "done", "She wants <i>olive trees</i>")
        self.assertNotIn("undo", answer)
        self.assertFalse(step.active)
        self.assertIn("She wants &lt;i&gt;olive trees&lt;/i&gt;", "".join(self.lead.message_ids.mapped("body")))
        self.assertEqual(self.part("owen", "follow_ups")["count"], 0)

    def test_only_those_of_customers(self):
        self.users["dana"].partner_id.activity_schedule(
            "mail.mail_activity_data_todo", date_deadline=self.today - timedelta(days=2), user_id=self.users["dana"].id)
        self.assertEqual(self.part("dana", "follow_ups")["count"], 0)
