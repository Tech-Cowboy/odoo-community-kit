from datetime import date, timedelta

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import JsonRpcException, freeze_time, tagged

from odoo.addons.staff_own.tests.common import NO, StaffCase

SECRET = ("stored_goes_well", "stored_work_on", "stored_private_note", "stored_answer_1")


@tagged("post_install", "-at_install")
class TestReviews(StaffCase):

    def setUp(self):
        super().setUp()
        self.review = self.by("Dana", self.env["staff.review"]).create({
            "employee_id": self.people["Owen"].id, "goes_well": "Careful with plants", "work_on": "Ask earlier", "private_note": "May lead the team soon",
            "goal_ids": [(0, 0, {"name": "Learn the irrigation computer", "due": fields.Date.today() + timedelta(days=3)})]})

    def answer(self, who="Owen"):
        self.by("Dana", self.review).action_ask()
        self.by(who, self.review).write({"answer_1": "The tomatoes"})
        self.by(who, self.review).action_send()

    # ------------------------------------------------------------ who sees what, and when
    def test_nothing_is_seen_before_they_are_asked(self):
        self.assertHidden("Owen", self.review, "date")
        self.assertHidden("Owen", self.review.goal_ids, "name")

    def test_the_managers_part_is_seen_when_it_is_done_and_not_before(self):
        self.by("Dana", self.review).action_ask()
        for step in ("asked", "ready", "done"):
            mine = self.by("Owen", self.review)
            self.assertEqual(mine.state, step)
            seen = step == "done"
            self.assertEqual([mine.goes_well, mine.work_on], ["Careful with plants", "Ask earlier"] if seen else [False, False])
            self.assertEqual(mine.goal_ids.mapped("name"), ["Learn the irrigation computer"] if seen else [])
            self.assertFalse(mine.private_note)
            if not seen:  # guessing doesn't help either
                self.assertFalse(mine.search([("goal_ids.name", "like", "Learn%")]))
            if step == "asked":
                self.by("Owen", self.review).write({"answer_1": "The tomatoes"})
                self.by("Owen", self.review).action_send()
            elif step == "ready":
                self.by("Dana", self.review).action_done()

    def test_answers_are_seen_when_they_are_sent_and_not_before(self):
        self.by("Dana", self.review).action_ask()
        self.by("Owen", self.review).write({"answer_1": "The tomatoes"})
        self.by("Dana", self.review).write({"goes_well": "Careful", "date": "2030-01-01"})  # saving their part doesn't touch the answers
        for who in ("Dana", "Alex"):
            self.assertFalse(self.by(who, self.review).answer_1)
            self.assertFalse(self.rpc(who, self.review, "web_read", specification={"answer_1": {}})[0]["answer_1"])
        self.assertEqual(self.by("Owen", self.review).answer_1, "The tomatoes")
        self.by("Owen", self.review).write({"answer_2": "More plants"})
        self.by("Owen", self.review).action_send()
        self.assertEqual([self.by("Dana", self.review).answer_1, self.review.answer_2], ["The tomatoes", "More plants"])

    def test_answers_that_are_not_sent_stay_theirs(self):
        """Also when the manager goes on without them, and when the review is done."""
        self.by("Dana", self.review).action_ask()
        self.by("Owen", self.review).write({"answer_1": "Not sure I want to stay"})
        self.by("Dana", self.review).action_skip()
        for step in ("ready", "done"):
            for who in ("Dana", "Alex"):
                self.assertEqual((self.by(who, self.review).state, self.by(who, self.review).answer_1), (step, False))
                self.assertFalse(self.rpc(who, self.review, "web_read", specification={"answer_1": {}})[0]["answer_1"])
            self.assertEqual(self.by("Owen", self.review).answer_1, "Not sure I want to stay")
            if step == "ready":
                self.by("Dana", self.review).action_done()
        with self.assertRaises(NO):  # it is over
            self.by("Owen", self.review).action_send()

    def test_answers_can_come_late(self):
        """The manager went on while they were still writing. Nothing they type is lost, and they can send it."""
        self.by("Dana", self.review).action_ask()
        self.by("Dana", self.review).action_skip()
        self.by("Owen", self.review).write({"answer_1": "The tomatoes"})
        self.by("Owen", self.review).action_send()
        self.assertEqual((self.by("Dana", self.review).state, self.by("Dana", self.review).answer_1), ("ready", "The tomatoes"))
        self.assertEqual(self.written_to(self.review), ["Owen Test", "Dana Test"])
        for act in (lambda mine: mine.write({"answer_1": "Something else"}), lambda mine: mine.action_send()):
            with self.assertRaises(NO):  # what is sent is sent
                act(self.by("Owen", self.review))

    def test_typing_does_not_show_what_is_not_theirs(self):
        """The form may say that it is done, sent, or about somebody else. What counts is what is saved."""
        part, words = ("goes_well", "work_on", "private_note"), ("answer_1", "answer_2")
        self.by("Dana", self.review).action_ask()
        self.by("Owen", self.review).write({"answer_1": "The tomatoes"})
        own = self.by("Alex", self.env["staff.review"]).create({"employee_id": self.people["Dana"].id, "goes_well": "A lot", "private_note": "Raise in May"})
        self.by("Alex", own).action_ask()
        lena = self.people["Lena"].id
        for values in ({"state": "done"}, {"mine": False}, {"employee_id": lena}, {"state": "done", "answer_1": "x"}):
            answer = self.typed("Owen", self.review, values, *part)
            self.assertFalse([word for word in ("Careful", "earlier", "lead the team") if word in answer], values)
        for values in ({"employee_id": lena}, {"mine": False}, {"state": "done"}, {"employee_id": lena, "answer_1": "x"}):
            answer = self.typed("Dana", own, values, *part)
            self.assertFalse([word for word in ("A lot", "Raise") if word in answer], values)
        for values in ({"state": "ready"}, {"sent": True}, {"mine": True}, {"employee_id": self.people["Dana"].id}, {"state": "done", "sent": True, "goes_well": "x"}):
            self.assertNotIn("tomatoes", self.typed("Dana", self.review, values, *words), values)
        goals = self.env["staff.review.goal"]  # a new goal brings the whole review along
        for review, values, hidden in ((own, {"employee_id": lena, "mine": False}, "Raise"), (self.review, {"state": "ready", "sent": True}, "tomatoes")):
            answer = self.typed("Dana", goals, {"review_id": {"id": review.id, **values}}, review_id={"fields": {name: {} for name in (*part, *words)}})
            self.assertNotIn(hidden, answer)
        self.assertIn("2030-01-01", self.typed("Dana", self.review, {"date": "2030-01-01"}, "date"))  # what they may type still arrives

    def test_what_is_typed_stays_when_another_person_is_chosen(self):
        answer = self.rpc("Dana", self.review, "onchange", {"goes_well": "Typed just now", "employee_id": self.people["Lena"].id}, ["employee_id"], {"goes_well": {}, "display_name": {}})
        self.assertIn("Lena", answer["value"]["display_name"])
        self.assertNotIn("goes_well", answer["value"])  # the page keeps what is there

    def test_writing_one_thing_leaves_the_others(self):
        self.by("Dana", self.review).write({"work_on": "Ask much earlier"})
        dana = self.by("Dana", self.review)
        self.assertEqual([dana.goes_well, dana.work_on, dana.private_note], ["Careful with plants", "Ask much earlier", "May lead the team soon"])

    def test_nobody_answers_for_somebody_else(self):
        self.answer()
        words = {"answer_1": "Words he never said", "question_1": "?"}
        for review in (self.by("Dana", self.review).copy(), self.by("Dana", self.review).with_context(default_answer_1="x").create({"employee_id": self.people["Owen"].id, **words})):
            self.assertFalse(review.sudo().answer_1 or review.sudo().stored_answer_1 or review.question_1)

    def test_the_private_note_never_gets_out(self):
        self.answer()
        self.by("Dana", self.review).action_done()
        self.assertEqual(self.by("Alex", self.review).private_note, "May lead the team soon")
        mine, web = self.by("Owen", self.review), {"private_note": {}, "goes_well": {}}
        self.assertFalse(mine.export_data(["private_note"])["datas"][0][0])
        self.assertEqual(self.rpc("Owen", self.review, "web_read", specification=web)[0], {"id": self.review.id, "private_note": False, "goes_well": "Careful with plants"})
        for who in ("Owen", "Dana", "Alex"):  # the stored fields are for the code only
            for name in SECRET:
                with self.assertRaises(NO):
                    self.by(who, self.review).read([name])
                with self.assertRaises(NO):
                    self.by(who, self.review).export_data([name])
                with self.assertRaises(NO):  # guessing it letter by letter
                    self.by(who, self.review).search([(name, "like", "May%")])
                with self.assertRaises(NO):
                    self.by(who, self.review)._read_group([], [name], ["__count"])
                with self.assertRaises(NO):
                    self.by(who, self.review).search([], order=name)
        with self.assertRaises(ValueError):
            mine.search([("private_note", "like", "May%")])

    def test_nobody_reads_the_review_of_somebody_else(self):
        self.answer()
        self.by("Dana", self.review).action_done()
        self.assertHidden("Lena", self.review, "question_1")
        self.assertHidden("Lena", self.review.goal_ids, "name")
        for values in ({"answer_1": "x"}, {"date": "2030-01-01"}):
            with self.assertRaises(NO):
                self.by("Lena", self.review).write(values)
        with self.assertRaises(NO):
            self.by("Lena", self.review.goal_ids).write({"reached": True})
        with self.assertRaises(NO):
            self.by("Lena", self.review).unlink()

    def test_attachments_and_messages_follow_the_review(self):
        self.by("Dana", self.review).action_ask()
        file = self.by("Dana", self.env["ir.attachment"]).create({"name": "notes.txt", "raw": "aGk=", "res_model": "staff.review", "res_id": self.review.id})
        self.assertEqual(self.file("Dana", f"/web/content/{file.id}").status_code, 200)
        self.assertEqual(self.file("Lena", f"/web/content/{file.id}").status_code, 404)
        message = self.env["mail.message"].search([("model", "=", "staff.review"), ("res_id", "=", self.review.id)])
        self.assertTrue(self.by("Owen", message).body)
        with self.assertRaises(AccessError):
            self.by("Lena", message).read(["body"])
        self.assertNotIn("Careful", message.body)

    # ------------------------------------------------------------ who does what
    def test_a_manager_is_like_anybody_else_in_their_own_review(self):
        for who, manager in (("Dana", "Alex"), ("Alex", "Dana")):
            with self.assertRaises(NO):
                self.by(who, self.env["staff.review"]).create({"employee_id": self.people[who].id, "reviewer_id": self.users[manager].id})
            own = self.by(manager, self.env["staff.review"]).create({"employee_id": self.people[who].id, "goes_well": "A lot", "private_note": "Raise in May"})
            self.assertHidden(who, own, "date")
            self.by(manager, own).action_ask()
            mine = self.by(who, own)
            self.assertFalse(mine.goes_well or mine.private_note)
            for values in ({"goes_well": "Everything"}, {"private_note": "x"}, {"reviewer_id": self.users[who].id}, {"goal_ids": [(0, 0, {"name": "x"})]}, {"employee_id": self.people["Lena"].id}):
                with self.assertRaises(NO):
                    self.by(who, own).write(values)
            for button in ("action_skip", "action_done", "action_open_again", "action_remind", "action_ask"):
                with self.assertRaises(NO):
                    getattr(self.by(who, own), button)()
            with self.assertRaises(NO):
                self.by(who, own).unlink()
            self.by(who, own).write({"answer_2": "More plants"})
            self.by(who, own).action_send()
            self.by(manager, own).action_done()
            self.assertEqual(self.by(who, own).goes_well, "A lot")
            self.assertFalse(self.by(who, own).private_note)

    def test_nobody_gets_into_their_own_review_from_the_side(self):
        own = self.by("Alex", self.env["staff.review"]).create({"employee_id": self.people["Dana"].id, "goes_well": "A lot"})
        self.by("Alex", own).action_ask()
        for values in ({"review_id": own.id}, {"review_id": own.id, "name": "Dana gets a raise"}):
            with self.assertRaises(NO):  # a goal of somebody else becomes one of hers
                self.by("Dana", self.review.goal_ids).write(values)
        with self.assertRaises(JsonRpcException):
            self.rpc("Dana", self.review.goal_ids, "write", {"review_id": own.id})
        with self.assertRaises(NO):  # praise that was written about Owen
            self.by("Dana", self.review).write({"employee_id": self.people["Dana"].id, "reviewer_id": self.users["Alex"].id})
        self.assertEqual((self.review.employee_id, self.review.goal_ids.review_id), (self.people["Owen"], self.review))
        away = self.env["hr.employee"].create({"name": "Nick Test", "company_id": self.env["res.company"].create({"name": "Somewhere else"}).id})
        with self.assertRaises(NO):  # nor to somebody they couldn't plan one for
            self.by("Dana", self.review).write({"employee_id": away.id})
        self.by("Dana", self.review).write({"employee_id": self.people["Lena"].id})  # while it is planned, it can still be somebody else's

    def test_what_they_have_read_does_not_change_or_go_away(self):
        self.answer()
        self.by("Dana", self.review).action_done()
        goal = self.by("Dana", self.review.goal_ids)
        for act in (lambda: goal.write({"name": "Work every Sunday"}), lambda: goal.write({"due": "2030-01-01"}), lambda: goal.unlink(),
                    lambda: self.by("Dana", self.env["staff.review.goal"]).create({"review_id": self.review.id, "name": "Work every Sunday"}),
                    lambda: self.by("Dana", self.review).write({"goal_ids": [(1, goal.id, {"name": "Work every Sunday"})]}), lambda: self.by("Dana", self.review).unlink()):
            with self.assertRaises(NO):
                act()
        self.by("Dana", self.review).write({"goal_ids": [(1, goal.id, {"reached": True})]})
        before = self.written_to(self.review)
        self.by("Dana", self.review).action_open_again()
        self.assertEqual(self.written_to(self.review)[len(before):], ["Owen Test"])  # who could read it hears that it is open again
        self.by("Dana", self.review.goal_ids).write({"name": "Learn ordering"})
        self.by("Dana", self.review).action_done()
        self.assertEqual(self.by("Owen", self.review).goal_ids.name, "Learn ordering")

    def test_everybody_writes_only_their_part(self):
        self.by("Dana", self.review).action_ask()
        for values in ({"state": "done"}, {"goes_well": "Everything"}, {"date": "2030-01-01"}, {"question_1": "?"}, {"goal_ids": [(0, 0, {"name": "x"})]}):
            with self.assertRaises(NO):
                self.by("Owen", self.review).write(values)
        for values in ({"answer_1": "Words he never said"}, {"state": "done"}, {"employee_id": self.people["Lena"].id}, {"reviewer_id": self.users["Owen"].id}):
            with self.assertRaises(NO):
                self.by("Dana", self.review).write(values)
        for button in ("action_skip", "action_done", "action_open_again", "action_remind"):
            with self.assertRaises(NO):
                getattr(self.by("Owen", self.review), button)()
        with self.assertRaises(NO):  # nothing answered yet
            self.by("Owen", self.review).action_send()
        self.by("Owen", self.review).write({"answer_1": "The tomatoes"})
        self.by("Owen", self.review).action_send()
        with self.assertRaises(NO):  # what is sent is sent
            self.by("Owen", self.review).write({"answer_1": "Something else"})

    def test_what_is_done_stays_until_it_is_opened_again(self):
        self.answer()
        with self.assertRaises(NO):  # nothing to read for them
            self.by("Dana", self.review).write({"goes_well": False, "work_on": False})
            self.by("Dana", self.review).action_done()
        self.by("Dana", self.review).action_done()
        with self.assertRaises(NO):
            self.by("Dana", self.review).write({"goes_well": "Something else"})
        self.by("Dana", self.review).write({"private_note": "Raise in May"})
        self.by("Dana", self.review.goal_ids).write({"reached": True})
        self.by("Dana", self.review).action_open_again()
        self.assertFalse(self.by("Owen", self.review).goes_well)

    def test_a_new_one_starts_at_the_start(self):
        new = self.by("Dana", self.env["staff.review"]).with_context(default_state="done").create({"employee_id": self.people["Lena"].id, "state": "done"})
        self.assertEqual(new.state, "planned")
        with self.assertRaises(NO):
            self.by("Owen", self.env["staff.review"]).create({"employee_id": self.people["Owen"].id})
        with self.assertRaises(NO):  # somebody has to lead it who can open it
            self.by("Dana", self.env["staff.review"]).create({"employee_id": self.people["Lena"].id, "reviewer_id": self.users["Owen"].id})
        with self.assertRaises(NO):
            self.by("Dana", self.env["staff.review"]).create({"employee_id": self.people["Alex"].id, "reviewer_id": self.users["Alex"].id})

    # ------------------------------------------------------------ messages
    def test_everybody_gets_each_message_once(self):
        self.by("Dana", self.review).action_ask()
        self.by("Dana", self.review).action_ask()
        self.by("Dana", self.review).action_remind()  # asked today already
        self.assertEqual(self.written_to(self.review), ["Owen Test"])
        self.review.sudo().reminded_on = fields.Date.today() - timedelta(days=2)
        self.by("Dana", self.review).action_remind()
        self.by("Dana", self.review).action_remind()
        self.assertEqual(self.written_to(self.review), ["Owen Test"] * 2)
        self.by("Owen", self.review).write({"answer_1": "The tomatoes"})
        self.by("Owen", self.review).action_send()
        self.by("Dana", self.review).action_done()
        self.assertEqual(self.written_to(self.review), ["Owen Test"] * 2 + ["Dana Test", "Owen Test"])

    def test_a_message_is_in_the_language_of_its_reader(self):
        self.env["res.lang"]._activate_lang("de_DE")
        self.users["Owen"].lang = "de_DE"
        self.by("Dana", self.review).write({"date": "2030-03-11"})
        self.by("Dana", self.review).action_ask()
        self.assertIn("Montag", self.env["mail.message"].search([("model", "=", "staff.review"), ("res_id", "=", self.review.id)]).subject)

    def test_when_the_manager_has_left_the_others_take_over(self):
        def talks(who):
            return [line["id"] for part in self.by(who, self.env["staff.desk"]).load()["parts"] if part["order"] == 110 for line in part["lines"]]

        self.by("Dana", self.review).action_ask()
        self.by("Owen", self.review).write({"answer_1": "The tomatoes"})
        self.assertNotIn(self.review.id, talks("Alex"))
        self.users["Dana"].active = False
        self.assertIn(self.review.id, talks("Alex"))
        before = self.written_to(self.review)
        self.by("Owen", self.review).action_send()
        self.assertIn("Alex Test", "".join(self.written_to(self.review)[len(before):]))
        self.assertNotIn("Dana Test", "".join(self.written_to(self.review)[len(before):]))

    def test_somebody_without_a_login_can_be_talked_to_as_well(self):
        review = self.by("Dana", self.env["staff.review"]).create({"employee_id": self.people["Theo"].id, "goes_well": "Fast"})
        self.by("Dana", review).action_ask()
        self.assertEqual(self.by("Dana", review).status, "Has no login")  # and not "Waiting for answers"
        self.by("Dana", review).action_remind()
        self.by("Dana", review).action_skip()
        self.by("Dana", review).action_done()
        self.assertEqual((review.state, self.written_to(review)), ("done", []))

    # ------------------------------------------------------------ settings, days and the start page
    def test_questions_come_from_the_settings_and_stay(self):
        settings = self.env["res.config.settings"].create({"review_question_1": "What was fun?", "review_question_3": False})
        settings.execute()
        self.by("Dana", self.review).action_ask()
        self.assertEqual((self.review.question_1, self.review.question_3), ("What was fun?", False))
        self.env.company.review_question_1 = "What else?"
        self.assertEqual(self.review.question_1, "What was fun?")

    @freeze_time("2026-03-10 03:00:00")  # still March 9 in Los Angeles
    def test_days_are_those_of_the_reader_also_when_the_company_is_on_utc(self):
        self.env.company.tz = "UTC"
        self.users["Dana"].tz = "America/Los_Angeles"
        dana = self.by("Dana", self.env["staff.review"])
        self.assertEqual(dana.create({"employee_id": self.people["Lena"].id}).date, date(2026, 3, 23))
        self.by("Dana", self.review).write({"date": "2026-03-09"})
        line = next(line for part in self.by("Dana", self.env["staff.desk"]).load()["parts"] if part["order"] == 110 for line in part["lines"] if line["id"] == self.review.id)
        self.assertFalse(line["late"])

    def test_the_start_page_says_what_waits(self):
        def lines(who, order):
            return [(line["name"], line["id"]) for part in self.by(who, self.env["staff.desk"]).load()["parts"] if part["order"] == order for line in part["lines"]]

        self.assertEqual(lines("Dana", 110), [("Owen Test", self.review.id)])
        self.assertFalse(lines("Owen", 20))
        self.by("Dana", self.review).action_ask()
        self.assertEqual(lines("Owen", 20), [("Talk with Dana Test", self.review.id)])
        self.assertFalse(lines("Lena", 20))
        self.by("Owen", self.review).write({"answer_1": "The tomatoes"})
        self.by("Owen", self.review).action_send()
        self.assertFalse(lines("Owen", 80))
        self.by("Dana", self.review).action_done()
        self.assertEqual(lines("Owen", 80), [("Learn the irrigation computer", self.review.id)])
        self.assertEqual(lines("Dana", 115), [("Owen Test", self.review.id)])
        self.assertFalse(lines("Dana", 110) + lines("Lena", 80) + lines("Alex", 115))

    def test_another_company_sees_nothing(self):
        other = self.env["res.company"].create({"name": "Somewhere else"})
        self.users["Dana"].write({"company_ids": [(4, other.id)]})
        self.assertFalse(self.by("Dana", self.env["staff.review"]).with_context(allowed_company_ids=other.ids).search([]))
        with self.assertRaises(JsonRpcException):
            self.rpc("Dana", self.review, "read", fields=["date"], context={"allowed_company_ids": other.ids})
        for button in ("action_ask", "action_skip", "action_done", "action_open_again", "action_remind"):
            with self.assertRaises(NO):
                getattr(self.by("Dana", self.review).with_context(allowed_company_ids=other.ids), button)()

    # ------------------------------------------------------------ talks that come again
    def done(self, **values):
        self.by("Dana", self.review).write(values)
        self.by("Dana", self.review).action_skip()
        self.by("Dana", self.review).action_done()
        return self.review.sudo().next_id

    @freeze_time("2026-03-10 16:00:00")
    def test_it_comes_again_next_year(self):
        following = self.done(date="2026-03-03", again="12")  # a Tuesday
        self.assertEqual((following.date, following.employee_id, following.reviewer_id, following.state, following.again),
                         (date(2027, 3, 2), self.people["Owen"], self.users["Dana"], "planned", "12"), "The Tuesday next to March 3")
        self.assertFalse(following.goes_well or following.private_note or following.goal_ids)
        self.assertEqual(self.by("Dana", self.review).next_on, following.date)
        self.assertFalse(self.by("Owen", self.review).next_on, "Nobody hears about it before they are asked")
        self.assertHidden("Owen", following, "date")
        with self.assertRaises(NO):
            self.by("Dana", self.review).read(["next_id"])

        def on_the_desk():
            return [line["id"] for part in self.by("Dana", self.env["staff.desk"]).load()["parts"] if part["order"] == 110 for line in part["lines"]]
        self.assertNotIn(following.id, on_the_desk())
        self.env["staff.review"]._cron_comes_again()
        self.assertFalse(self.written_to(following))
        with freeze_time("2027-02-10 16:00:00"):
            self.assertIn(following.id, on_the_desk())
            for _day in range(2):
                self.env["staff.review"]._cron_comes_again()
            self.assertEqual(self.written_to(following), ["Dana Test"], "Once, and only whoever leads it")
            self.by("Dana", following).action_ask()
            self.assertEqual(self.written_to(following), ["Dana Test", "Owen Test"])

    @freeze_time("2026-03-10 16:00:00")
    def test_open_again_takes_the_next_one_away(self):
        following = self.done(date="2024-01-10", again="6")
        self.assertEqual(following.date, date(2026, 7, 8), "Never in the past, and a Wednesday again")
        self.by("Dana", self.review).action_open_again()
        self.assertFalse(following.exists())
        self.by("Dana", self.review).again = "3"
        self.by("Dana", self.review).action_done()
        following = self.review.sudo().next_id
        self.assertEqual(following.date, date(2026, 4, 8))
        self.env.flush_all()
        self.env.cr.execute("UPDATE staff_review SET create_date = create_date - interval '1 day' WHERE id = %s", [following.id])
        self.by("Dana", following).date = "2026-04-20"
        self.by("Dana", self.review).action_open_again()
        self.by("Dana", self.review).action_done()
        self.assertEqual(self.review.sudo().next_id, following, "Somebody has changed the next one, so it stays, and there is only one")
        self.assertEqual(following.date, date(2026, 4, 20))

    def test_who_left_has_no_next_talk(self):
        self.users["Dana"].active = False
        self.review.write({"again": "12"})
        self.by("Alex", self.review).action_skip()
        self.by("Alex", self.review).action_done()
        self.assertEqual(self.review.sudo().next_id.reviewer_id, self.users["Alex"], "Dana left, so whoever finishes this one leads the next")
        self.by("Alex", self.review).action_open_again()
        self.people["Owen"].active = False
        self.by("Alex", self.review).action_done()
        self.assertFalse(self.review.sudo().next_id)
        self.assertFalse(self.env["staff.review"].search([("by_itself", "=", True)]))
