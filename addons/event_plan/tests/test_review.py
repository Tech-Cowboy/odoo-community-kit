"""What an independent review found, one test for each fault, so that none of them comes back."""

from datetime import timedelta

from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Command
from odoo.tests import new_test_user, tagged

from .common import CHICAGO, PlanCase, local


@tagged("post_install", "-at_install")
class TestThePlanFollows(PlanCase):

    def setUp(self):
        super().setUp()
        self.event = self.make_event()
        self.Plan.make(self.event.id, "checklist", self.small_list(Early={"user_id": self.lena.id}, Close={"user_id": self.lena.id}).id)
        self.plan = self.event._plan()

    def test_the_message_opens_the_first_task(self):
        """The project is private, so a button that opens it leads nowhere. Their own task they can open."""
        message = self.env["mail.message"].search([("subject", "=", "Your tasks for Spring open house")])
        first = self.plan.task_ids.filtered(lambda task: task.name == "Early")
        self.assertEqual((message.model, message.res_id), ("project.task", first.id))
        first.with_user(self.lena).check_access("read")
        with self.assertRaises(AccessError):
            self.plan.with_user(self.lena).check_access("read")

    def test_a_new_name_reaches_the_helpers(self):
        self.event.name = "Garden party"
        self.assertEqual(self.plan.name, "Garden party")
        self.assertEqual(self.plan.task_ids.with_user(self.lena)[0].project_id.sudo().display_name, "Garden party")
        self.plan.sudo().name = "Party, the inner circle"
        self.event.name = "Summer party"
        self.assertEqual(self.plan.name, "Party, the inner circle", "A name that somebody gave the project stays")

    def test_the_plan_goes_to_the_new_company_with_its_event(self):
        there = self.env["res.company"].create({"name": "Second garden"})
        tom = new_test_user(self.env, "tom", groups="base.group_user,event.group_event_user", company_id=there.id, company_ids=[Command.set(there.ids)])
        self.plan = self.plan.sudo()  # Dana doesn't belong to the second garden
        self.event.sudo().company_id = there
        self.assertEqual((self.plan.company_id, self.plan.task_ids.company_id), (there, there))
        self.assertEqual(len(self.plan.task_ids), 4)
        self.assertEqual(self.env["event.plan"].with_user(tom).with_company(there).load(self.event.id)["counts"]["all"], 4, "And there they see it")
        self.event.sudo().company_id = False
        self.assertFalse(self.plan.company_id)

    def test_an_event_with_slots_can_be_moved(self):
        self.event.write({"is_multi_slots": True, "event_slot_ids": [
            Command.create({"date": local(self.event.date_begin, CHICAGO).date(), "start_hour": hour, "end_hour": hour + 1}) for hour in (10, 13.5)]})
        day = local(self.event.date_begin, CHICAGO).date() + timedelta(days=7)
        self.assertIn("2 slots move along.", self.Plan.move_says(self.event.id, f"{day}T11:00"))
        self.Plan.move(self.event.id, f"{day}T11:00")
        self.assertEqual([(slot.date, slot.start_hour, slot.end_hour) for slot in self.event.event_slot_ids], [(day, 11, 12), (day, 14.5, 15.5)])
        self.assertEqual(local(self.event.date_begin, CHICAGO).isoformat(), f"{day}T11:00:00")
        with self.assertRaises(ValidationError):  # a slot can't go over midnight in Odoo: then nothing moves, and Odoo says why
            self.Plan.move(self.event.id, f"{day}T20:00")


@tagged("post_install", "-at_install")
class TestWhatTheDialogShows(PlanCase):

    def setUp(self):
        super().setUp()
        self.event = self.make_event()
        self.Plan.make(self.event.id, "checklist", self.small_list().id)
        self.task = self.event._plan().task_ids.filtered(lambda task: task.name == "Close")

    def shown(self):
        return next(one for one in self.Plan.load(self.event.id)["tasks"] if one["id"] == self.task.id)

    def save(self, **changed):
        """What the dialog sends when only this was changed."""
        shown = self.shown()
        self.Plan.save_task(self.event.id, self.task.id, {
            "name": shown["name"], "days": shown["days"], "user": shown["people"][:1] and shown["people"][0]["id"],
            "area": (shown["area"] or {}).get("id"), "hint": shown["hint"], **changed})

    def test_only_plain_short_notes_are_changed_in_the_dialog(self):
        for description, simple in (
                (False, True), ("<p>Call first</p>", True), ("<p>Call first</p><p>Then<br>write</p>", True), ("Just text", True),
                ("<p>Call <b>first</b></p>", False), ("<ul><li>Call</li></ul>", False), ('<p><a href="https://a.example">The list</a></p>', False),
                ('<p><img src="/web/image/1"></p>', False), ("<p>" + "Line. " * 80 + "</p>", False)):
            with self.subTest(description=description and description[:40]):
                self.task.description = description
                before = self.task.description
                self.assertEqual(self.shown()["hint_simple"], simple)
                self.save(name="Closer")
                self.assertEqual(self.task.description, before)
                self.save(hint="New")
                self.assertEqual(self.task.description, "<p>New</p>" if simple else before)

    def test_a_task_without_a_day_stays_so_when_it_is_renamed(self):
        self.task.date_deadline = False
        self.save(name="Some day")
        self.assertEqual((self.task.name, self.task.date_deadline), ("Some day", False))
        self.save(days=-3)
        self.assertEqual(self.task._days_from_event(), -3)
        self.save(days=False)
        self.assertFalse(self.task.date_deadline, "And back")
        self.save(days=0)
        self.assertEqual(self.task._days_from_event(), 0, "0 is the day itself, and not nothing")

    def test_another_area_leaves_the_other_tags(self):
        crew, press, stock = (self.env["project.tags"].create({"name": name}) for name in ("A crew", "B press", "C stock"))
        self.task.tag_ids = crew | press
        shown = self.shown()
        self.assertEqual((shown["area"]["name"], shown["more_tags"]), ("A crew", ["B press"]))
        self.save(name="Closer")
        self.assertEqual(self.task.tag_ids, crew | press)
        self.save(area=stock.id)
        self.assertEqual(self.task.tag_ids, press | stock)
        self.save(area=False)
        self.assertEqual(self.task.tag_ids, stock, "The one that is shown goes, the other one stays")


@tagged("post_install", "-at_install")
class TestRealAmounts(PlanCase):

    def setUp(self):
        super().setUp()
        self.event = self.make_event()
        self.band = self.env["event.plan.cost"].with_user(self.dana).create({"event_id": self.event.id, "name": "Band", "planned": 300, "real": 0})

    def line(self):
        budget = self.Plan.load(self.event.id)["budget"]
        shown = budget["sides"][0]["lines"][0]
        return shown["real"], shown["real_says"], budget["short"]

    def test_nothing_is_an_amount_too(self):
        self.assertEqual(self.line(), (False, "", "\N{MINUS SIGN} $300"), "Not known yet: the plan counts")
        self.band.write({"real": 0, "real_known": True})
        self.assertEqual(self.line(), (0, "$0", "$0"), "They play for free")
        self.Plan.pay(self.band.id, True)
        self.Plan.pay(self.band.id, False)
        self.assertEqual(self.line(), (0, "$0", "$0"))
        self.band.write({"real": 0, "real_known": False})
        self.assertEqual(self.line(), (False, "", "\N{MINUS SIGN} $300"), "Emptied again")

    def test_the_tick_takes_back_what_it_filled_in(self):
        self.Plan.pay(self.band.id, True)
        self.assertEqual(self.line(), (False, "$300", "\N{MINUS SIGN} $300"))
        self.Plan.pay(self.band.id, False)
        self.assertEqual((self.band.real, self.line()), (0, (False, "", "\N{MINUS SIGN} $300")))
        self.band.real = 280
        self.Plan.pay(self.band.id, True)
        self.Plan.pay(self.band.id, False)
        self.assertEqual(self.line(), (280, "$280", "\N{MINUS SIGN} $280"), "What was typed stays")
        self.band.planned = 250
        self.assertEqual(self.band.real, 280)

    def test_a_changed_plan_leaves_what_was_paid(self):
        self.Plan.pay(self.band.id, True)
        self.band.planned = 500
        self.assertEqual(self.band.real, 300)


@tagged("post_install", "-at_install")
class TestAnotherCompany(PlanCase):

    def test_nothing_gets_into_an_event_of_another_company(self):
        there = self.env["res.company"].create({"name": "Second garden"})
        mine, theirs = self.make_event(), self.env["event.event"].create({
            "name": "Theirs", "company_id": there.id, "date_begin": self.at("2027-03-06 10:00"), "date_end": self.at("2027-03-06 12:00")})
        for model, values in (("moment", {"start": self.at("2027-03-06 10:00")}), ("partner", {}), ("cost", {})):
            records = self.env[f"event.plan.{model}"].with_user(self.dana)
            line = records.create({"event_id": mine.id, "name": "Mine", **values})
            for way, sneak in (
                    ("write", lambda line=line: line.write({"event_id": theirs.id})),
                    ("create", lambda records=records, values=values: records.create({"event_id": theirs.id, "name": "Sneaky", **values})),
                    ("context", lambda records=records, values=values: records.with_context(default_event_id=theirs.id).create({"name": "Sneaky", **values})),
                    ("copy", lambda line=line: line.copy({"event_id": theirs.id})),
                    ("event", lambda line=line, model=model: theirs.with_user(self.dana).write({f"plan_{model}_ids": [Command.link(line.id)]}))):
                with self.subTest(model=model, way=way), self.assertRaises(AccessError):
                    sneak()
            self.assertFalse(self.env[f"event.plan.{model}"].search([("event_id", "=", theirs.id)]))

    def test_nor_into_their_checklists(self):
        there = self.env["res.company"].create({"name": "Second garden"})
        mine = self.env["event.plan.checklist"].with_user(self.dana).create({
            "name": "Mine", "line_ids": [Command.create({"name": "Call"})], "moment_ids": [Command.create({"name": "Open", "minutes": 5})]})
        theirs = self.env["event.plan.checklist"].create({"name": "Theirs", "company_id": there.id})
        for line in (mine.line_ids, mine.moment_ids):
            with self.subTest(model=line._name), self.assertRaises(AccessError):
                line.write({"checklist_id": theirs.id})
