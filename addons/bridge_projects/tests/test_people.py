from odoo.tests import new_test_user, tagged

from .common import ALEX, DANA, Case


@tagged("post_install", "-at_install")
class TestPeople(Case):

    def setUp(self):
        super().setUp()
        self.number_of_task = self.make_there("Load the van", user_ids=[ALEX])
        self.link()
        self.task = self.ours(self.number_of_task)
        self.row = self.there.rows["project.task"][self.number_of_task]

    def names(self):
        return {self.there.rows["project.tags"][number]["name"] for number in self.row["tag_ids"]}

    def test_several_companies(self):
        """Without a company, Odoo shows a project in all of them. And a name of the crew is somebody who works for the company of the bridge."""
        ours, other = self.env.user._bridge_company(), self.env["res.company"].create({"name": "Juniper Lane Shop"})
        shop = {"company_id": other.id, "company_ids": [(6, 0, other.ids)]}
        boss = new_test_user(self.env, "shop_boss", "project.group_project_manager", name="Dana Whitlock", email=self.dana.email, **shop)
        helper = new_test_user(self.env, "shop_helper", "base.group_user", name="Ida Berg", **shop)
        number = self.make_there("Water the ferns", user_ids=[DANA], tag_ids=[self.there.make("project.tags", name="Ida Berg")])
        self.arrive("task", number)
        task, project = self.ours(number), self.task.project_id
        self.assertEqual((project.company_id, task.company_id, task.user_ids), (ours, ours, self.dana))
        self.assertEqual((boss.bridge_user, helper in task.user_ids, task.tag_ids.name), (0, False, "Ida Berg"))
        self.assertFalse(self.projects.with_user(boss).search([("id", "=", project.id)]) or self.tasks.with_user(boss).search([("id", "=", task.id)]))

    def test_a_login_on_both_sides(self):
        """The same email address in other letters, or as the login."""
        self.assertEqual((self.dana.bridge_user, self.owen.bridge_user), (DANA, 0))
        self.task.user_ids = self.dana
        self.run_queue()
        self.assertEqual((sorted(self.row["user_ids"]), self.names()), ([ALEX, DANA], set()), "and whoever only works there stays on it")
        self.assertEqual((self.task.user_ids, self.task.bridge_also), (self.dana, "Alex Juniper"))
        self.there.put("project.task", self.number_of_task, user_ids=[ALEX])
        self.arrive("task", self.number_of_task)
        self.assertFalse(self.task.user_ids)

    def test_an_address_that_somebody_gave_themselves(self):
        """Everybody can change their own email address. With the boss's, Owen doesn't become the boss."""
        self.owen.with_user(self.owen).email = "alex@juniperlane.example"
        private = self.there.make("project.project", name="Salaries", tag_ids=[self.crew], user_id=ALEX, allowed_internal_user_ids=[ALEX], privacy_visibility="followers")
        self.arrive("project", private)
        self.compare()
        self.run_queue()
        project = self.projects.search([("bridge_number", "=", private)])
        self.assertEqual((self.owen.bridge_user, self.task.bridge_also, self.task.user_ids.ids), (0, "Alex Juniper", []))
        self.assertFalse(self.projects.with_user(self.owen).search([("id", "=", project.id)]))
        self.task.user_ids = self.owen
        self.task.with_user(self.owen).message_post(body="On my way", message_type="comment", subtype_xmlid="mail.mt_note")
        self.run_queue()
        self.assertEqual((self.row["user_ids"], self.names()), ([ALEX], {"Owen Pryce"}))
        note = [row for row in self.there.rows["mail.message"].values() if "On my way" in row["body"]][0]
        self.assertEqual((note["author_id"], note["email_from"]), (False, "Owen Pryce"))

    def test_a_login_only_here_is_a_tag_there(self):
        self.task.write({"user_ids": [(6, 0, (self.owen + self.dana).ids)], "tag_ids": [(0, 0, {"name": "Heavy", "color": 2})]})
        self.run_queue()
        self.assertEqual((sorted(self.row["user_ids"]), self.names()), ([ALEX, DANA], {"Owen Pryce", "Heavy"}))
        colors = {row["name"]: row["color"] for row in self.there.rows["project.tags"].values()}
        self.assertEqual((colors["Owen Pryce"], colors["Heavy"]), (10, 2), "a tag without a color would not show on the board")
        self.assertEqual(self.task.tag_ids.mapped("name"), ["Heavy"], "here he is on the task, so he needs no tag")
        self.task.user_ids -= self.owen
        self.run_queue()
        self.assertEqual(self.names(), {"Heavy"})

    def test_a_tag_there_gives_it_to_somebody_here(self):
        owen, wet = (self.there.make("project.tags", name=name) for name in ("Owen Pryce", "Wet"))
        self.there.put("project.task", self.number_of_task, tag_ids=[owen, wet])
        self.arrive("task", self.number_of_task)
        self.assertEqual((self.task.user_ids, self.task.tag_ids.mapped("name")), (self.owen, ["Wet"]))
        self.there.put("project.task", self.number_of_task, tag_ids=[wet])
        self.arrive("task", self.number_of_task)
        self.assertFalse(self.task.user_ids)

    def test_two_people_change_it_at_the_same_time(self):
        self.task.user_ids = self.owen
        self.run_queue()
        self.task.user_ids += self.lena
        self.there.put("project.task", self.number_of_task, tag_ids=[], user_ids=[ALEX, DANA])  # there: Owen off, Dana on
        self.run_queue()
        self.assertEqual((self.task.user_ids, self.names()), (self.lena + self.dana, {"Lena Marsh"}))

    def test_somebody_gets_a_login_there(self):
        self.task.user_ids = self.owen
        self.run_queue()
        self.there.rows["res.users"][30] = {
            "name": "Owen Pryce", "login": "owen@juniperlane.example", "email": "owen@juniperlane.example", "share": False, "partner_id": 1030}
        self.assertEqual(self.compare(), 1)
        self.run_queue()
        self.assertEqual((sorted(self.row["user_ids"]), self.names(), self.compare()), ([ALEX, 30], set(), 0), "the tag makes way for the real thing")

    def test_somebody_new_here_already_has_a_tag(self):
        theo = self.there.make("project.tags", name="Theo Banks")
        self.there.put("project.task", self.number_of_task, tag_ids=[theo])
        self.arrive("task", self.number_of_task)
        self.assertEqual((self.task.tag_ids.mapped("name"), self.task.user_ids.ids), (["Theo Banks"], []))
        user = new_test_user(self.env, "theo@juniperlane.example", "base.group_user", name="Theo Banks", email="theo@juniperlane.example")
        self.compare()
        self.run_queue()
        self.assertEqual((self.task.tag_ids.ids, self.task.user_ids), ([], user))

    def mails(self, *users):
        return self.env["mail.message"].search([
            ("message_type", "=", "user_notification"), ("partner_ids", "in", [user.partner_id.id for user in users]), ("model", "=", "project.task")])

    def test_who_hears_about_it(self):
        owen = self.there.make("project.tags", name="Owen Pryce")
        self.assertFalse(self.mails(self.owen, self.dana))
        self.there.put("project.task", self.number_of_task, tag_ids=[owen], user_ids=[ALEX, DANA])
        self.arrive("task", self.number_of_task)
        self.assertEqual((len(self.mails(self.owen)), len(self.mails(self.dana))), (1, 0), "Dana was told in Enterprise. Owen has only us.")
        self.task.user_ids -= self.dana
        self.run_queue()
        self.task.user_ids += self.dana
        self.assertEqual(len(self.mails(self.dana)), 1, "given to her here, so she is told here")
        self.run_queue()
        written = [values for model, method, values in self.there.calls if (model, method) == ("project.task", "write")]
        quiet = all(values["context"].get("mail_auto_subscribe_no_notify") for values in written)
        self.assertTrue(written and quiet, "the bridge makes Enterprise write to nobody")

    def test_nobody_hears_about_a_new_project(self):
        owen = self.there.make("project.tags", name="Owen Pryce")
        other = self.there.make("project.project", name="Summer sale", tag_ids=[self.crew])
        number = self.make_there("Print signs", project_id=other, tag_ids=[owen], stage_id=False)
        self.arrive("project", other)
        self.assertEqual((self.ours(number).user_ids, len(self.mails(self.owen))), (self.owen, 0))
