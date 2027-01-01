from datetime import date

from odoo.tests import tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestFollowUps(Nursery):
    def setUp(self):
        super().setUp()
        self.code = self.comes_in()
        self.contact = self.there.opportunities[self.code]["contactId"]
        # Eleven at night in Chicago is the next day in London. The day of the account counts.
        self.task = self.there.task(self.contact, "Call about the patio", "2027-01-08T05:00:00.000Z", self.dana_there, "Ask for a photo")
        self.start()
        self.mine = self.lead(self.code).with_user(self.dana)

    def todos(self, lead=None):
        lead = lead or self.mine
        return self.env["mail.activity"].with_context(active_test=False).search([("res_model", "=", "crm.lead"), ("res_id", "=", lead.id)], order="id")

    def test_a_task_there(self):
        [todo] = self.todos()
        self.assertRecordValues(todo, [{"summary": "Call about the patio", "date_deadline": date(2027, 1, 7), "user_id": self.dana.id, "active": True}])
        self.assertIn("Ask for a photo", todo.note)
        self.assertFalse(self.trips.filtered(lambda trip: trip.way == "out"), "What came from there doesn't go back")
        self.there.tasks[self.task].update(title="Call Ivy", dueDate="2027-01-10T16:00:00.000Z", assignedTo=self.sam_there)
        self.look()
        self.assertRecordValues(todo, [{"summary": "Call Ivy", "date_deadline": date(2027, 1, 10), "user_id": False}])
        self.assertIn("For Sam Reed in GoHighLevel", todo.note)
        self.there.tasks[self.task]["completed"] = True
        self.look()
        self.assertFalse(todo.active)
        self.assertIn("Done in GoHighLevel: Call Ivy", self.mine.message_ids[0].body)
        self.assertFalse(self.asked())
        self.look()
        self.assertEqual(len(self.todos()), 1)

    def test_done_here_is_done_there(self):
        self.todos().with_user(self.dana).action_feedback("She sends one tonight")
        self.round()
        self.assertTrue(self.there.tasks[self.task]["completed"])
        self.assertEqual(self.there.tasks[self.task]["dueDate"], "2027-01-08T05:00:00.000Z", "Nothing else is touched")
        self.look()
        self.assertFalse(self.todos().active)

    def test_another_day(self):
        """The hour stays, also when the clocks change in between."""
        self.todos().with_user(self.dana).date_deadline = date(2027, 6, 1)
        self.round()
        self.assertEqual(self.there.tasks[self.task]["dueDate"], "2027-06-02T04:00:00.000Z", "Still eleven at night in Chicago")
        self.look()
        self.assertEqual(self.todos().date_deadline, date(2027, 6, 1))

    def test_a_follow_up_here(self):
        self.mine.activity_schedule("mail.mail_activity_data_call", date(2027, 1, 12), summary="Call about the quote", user_id=self.dana.id)
        self.mine.activity_schedule("mail.mail_activity_data_todo", date(2027, 1, 13), summary="Load the truck", user_id=self.lena.id)
        self.round()
        _old, call, truck = self.there.tasks.values()
        self.assertEqual((call["title"], call["dueDate"], call["assignedTo"]), ("Call about the quote", "2027-01-12T18:00:00.000Z", self.dana_there))
        self.assertFalse(call["completed"])
        self.assertEqual((truck["assignedTo"], truck["body"]), (None, "For Lena Test in Odoo"))
        self.look()
        self.assertEqual(len(self.todos()), 3)
        self.todos()[1].unlink()
        self.round()
        self.assertEqual(len(self.there.tasks), 2, "Taken off here is taken off there")
        del self.there.tasks[truck["id"]]
        self.look()
        self.assertEqual(self.todos().mapped("summary"), ["Call about the patio"], "And the other way round")

    def test_a_deleted_lead_leaves_its_tasks(self):
        self.mine.sudo().unlink()
        self.round()
        self.assertIn(self.task, self.there.tasks)

    def test_tasks_of_others_stay_there(self):
        self.there.task(self.there.contact("Nora Finch"), "Not for Odoo", "2027-01-08T15:00:00.000Z")
        self.look()
        self.assertEqual(self.env["mail.activity"].search_count([("summary", "=", "Not for Odoo")]), 0)

    def test_the_newest_open_lead_gets_it(self):
        self.there.duplicates = True
        second = self.there.opportunity(self.contact, self.yard, name="Hedge")
        third = self.there.opportunity(self.contact, self.yard, name="Old one", status="lost")
        self.there.task(self.contact, "Measure", "2027-01-08T15:00:00.000Z")
        self.look()
        self.assertEqual(self.todos(self.lead(second)).summary, "Measure")
        self.assertFalse(self.todos(self.lead(third)))

    def test_it_arrived_but_the_answer_did_not(self):
        self.mine.activity_schedule("mail.mail_activity_data_todo", date(2027, 1, 13), summary="Only once", user_id=self.dana.id)
        self.there.task(self.contact, "Only once", "2027-01-13T18:00:00.000Z", self.dana_there)
        self.assertEqual((self.trips[0].kind, self.trips[0].state), ("task", "wait"))
        self.trips[0].tries = 1
        self.round()
        self.look()
        self.assertEqual(len(self.there.tasks), 2)
        self.assertEqual(len(self.todos()), 2)
