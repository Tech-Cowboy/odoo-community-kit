import json

from odoo.exceptions import AccessError
from odoo.tests import HttpCase, tagged

from .there import DANA, BridgeCase


@tagged("post_install", "-at_install")
class TestFollowups(BridgeCase):

    def setUp(self):
        super().setUp()
        self.number, self.lead = self.arrive()

    def there_todo(self):
        [todo] = self.there.tables["mail.activity"].values()
        return todo

    def heard(self, number):
        self.jobs._add_work("in", "lead_todo", number)
        self.run_queue()

    def plan(self, **values):
        return self.lead.with_user(self.owen).activity_schedule(
            "mail.mail_activity_data_call", summary="Ask about the pots", date_deadline="2026-06-04", **values)

    def test_planned_here(self):
        todo = self.plan(user_id=self.owen.id)
        self.run_queue()
        row = self.there_todo()
        self.assertEqual(
            (row["summary"], row["date_deadline"], row["user_id"], row["activity_type_id"]), ("Owen Pryce: Ask about the pots", "2026-06-04", False, 1))
        self.heard(todo.bridge_todo)
        self.assertEqual((todo.summary, todo.user_id), ("Ask about the pots", self.owen), "His name isn't added again and again")
        todo.with_user(self.owen).date_deadline = "2026-06-05"
        self.run_queue()
        self.assertEqual((row["date_deadline"], row["summary"]), ("2026-06-05", "Owen Pryce: Ask about the pots"))
        todo.with_user(self.owen).action_feedback(feedback="White ones")
        self.run_queue()
        self.assertEqual((row["active"], row["feedback"]), (False, "White ones"))
        self.assertEqual(self.leads._bridge_compare(), 0)

    def test_nobody_chooses_the_number(self):
        """With it, a follow-up here would change any follow-up over there, and take it off."""
        todo = self.plan(user_id=self.owen.id).with_user(self.owen)
        for wrong in (lambda: todo.write({"bridge_todo": 7}), lambda: self.plan(bridge_todo=7)):
            self.assertRaises(AccessError, wrong)

    def test_planned_there(self):
        number = self.there.add("mail.activity", res_id=self.number, summary="Send a drawing", date_deadline="2026-06-08", user_id=DANA)
        self.heard(number)
        todo = self.lead.activity_ids
        self.assertEqual((todo.summary, str(todo.date_deadline), todo.user_id, todo.activity_type_id.name), ("Send a drawing", "2026-06-08", self.dana, "Call"))
        notices = [("message_type", "=", "user_notification"), ("res_id", "=", self.lead.id), ("model", "=", "crm.lead")]
        self.assertFalse(self.env["mail.message"].search_count(notices))
        self.there.tables["mail.activity"][number].update(active=False, feedback="Sent")
        self.heard(number)
        self.assertEqual((todo.active, todo.feedback), (False, "Sent"))

    def test_planned_there_for_somebody_who_only_has_a_login_here(self):
        self.heard(self.there.add("mail.activity", res_id=self.number, summary="Owen Pryce: call her back", date_deadline="2026-06-08"))
        self.assertEqual((self.lead.activity_ids.user_id, self.lead.activity_ids.summary), (self.owen, "call her back"))

    def test_taken_off(self):
        todo = self.plan(user_id=self.owen.id)
        self.run_queue()
        todo.with_user(self.owen).unlink()
        self.run_queue()
        self.assertFalse(self.there.tables["mail.activity"])
        number = self.there.add("mail.activity", res_id=self.number, summary="Send a drawing", date_deadline="2026-06-08")
        self.heard(number)
        self.there.tables["mail.activity"].pop(number)
        self.heard(number)
        self.assertFalse(self.lead.activity_ids)

    def test_nothing_twice(self):
        todo = self.plan(user_id=self.owen.id)
        self.run_queue()
        number = todo.bridge_todo
        todo.with_user(self.env.user).with_context(from_bridge=True).write({"bridge_todo": 0, "bridge_agreed": False})  # an earlier try broke off
        self.heard(number)
        self.jobs._add_work("out", "lead_todo", todo.id)
        self.run_queue()
        self.assertEqual((todo.bridge_todo, len(self.there.tables["mail.activity"]), len(self.lead.activity_ids)), (number, 1, 1))

    def test_a_new_lead_brings_its_followups_and_the_comparison_finds_the_rest(self):
        number = self.there.add("crm.lead", name="A hedge")
        self.there.add("mail.activity", res_id=number, summary="Measure the driveway", date_deadline="2026-06-08")
        lead = self.changed(number)
        self.assertEqual(lead.activity_ids.summary, "Measure the driveway")
        self.there.add("mail.activity", res_id=number, summary="Send the price", date_deadline="2026-06-10")
        lead.with_context(from_bridge=True).activity_ids.summary = "Measure both sides"
        self.assertEqual(self.leads._bridge_compare(), 2)
        self.run_queue()
        self.assertEqual(sorted(lead.activity_ids.mapped("summary")), ["Measure both sides", "Send the price"])
        self.assertEqual(self.leads._bridge_compare(), 0)

    def test_planned_before_the_lead_travelled(self):
        self.setting("bridge_leads.which", "none")
        lead = self.leads.create({"name": "A hedge", "user_id": self.owen.id})
        lead.activity_schedule("mail.mail_activity_data_call", summary="Measure it", date_deadline="2026-06-08", user_id=self.owen.id)
        self.setting("bridge_leads.which", "all")
        self.leads._bridge_compare()
        self.run_queue()  # the lead
        self.run_queue()  # what is planned for it
        [row] = self.there.tables["mail.activity"].values()
        self.assertEqual((row["res_id"], row["summary"]), (lead.bridge_lead, "Owen Pryce: Measure it"))

    def test_call_today(self):
        today = self.env.ref("bridge_leads.lead_today")
        self.lead.user_id = self.owen
        todo = self.plan(user_id=self.owen.id)
        leads = self.env["crm.lead"].with_user(self.owen)
        domain = [("my_activity_date_deadline", "<=", "today")]
        self.assertEqual(today.domain, '[("my_activity_date_deadline", "<=", "today")]')
        todo.date_deadline = "2020-01-01"
        self.assertEqual(leads.search(domain), self.lead)
        todo.date_deadline = "2999-01-01"
        self.assertFalse(leads.search(domain))


@tagged("post_install", "-at_install")
class TestHook(HttpCase):

    def test_what_enterprise_may_say(self):
        """The webhook takes a model and a number, nothing else, and only with the secret."""
        jobs = self.env["staff.bridge.job"]
        self.env["ir.config_parameter"].set_str("staff_bridge.secret", "abc")
        jobs.search([]).unlink()

        def call(secret="abc", **message):
            return self.url_open(f"/bridge/hook/{secret}", data=json.dumps(message), headers={"Content-Type": "application/json"}).status_code
        for model in ("crm.lead", "mail.message", "mail.activity"):
            self.assertEqual(call(_model=model, _id=5), 200)
        self.assertLessEqual({"lead", "lead_message", "lead_todo"}, set(jobs.search([]).mapped("kind")), "Others may listen to messages too")
        jobs.search([]).unlink()
        self.assertEqual(call(secret="wrong", _model="mail.message", _id=5), 404)
        for number in ("5", -1, None, True):
            call(_model="mail.message", _id=number)
        self.assertFalse(jobs.search([]))
