from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from psycopg2.errors import CheckViolation, UniqueViolation

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Command
from odoo.tests import Form, tagged
from odoo.tools import html2plaintext, mute_logger

from ..clock import today_in
from .common import CHICAGO, PlanCase, local


@tagged("post_install", "-at_install")
class TestMaking(PlanCase):

    def dates(self, event):
        first = local(event.date_begin, CHICAGO).date()
        return {task.name: (local(task.date_deadline, CHICAGO).date() - first).days for task in event._plan().task_ids}

    def test_the_list_fills_itself(self):
        event = self.make_event()
        data = self.Plan.make(event.id, "checklist", self.house.id)
        plan = event._plan()
        self.assertEqual(data["counts"]["all"], 40)
        self.assertEqual(self.dates(event), {line.name: line.offset for line in self.house.line_ids})
        self.assertEqual({local(task.date_deadline, CHICAGO).time() for task in plan.task_ids}, {time(17)},
                         "Due at five where the event is, also after the clocks changed")
        self.assertEqual((plan.name, plan.user_id, plan.privacy_visibility), ("Spring open house", self.dana, "followers"))
        water = plan.task_ids.filtered(lambda task: task.name.startswith("Water"))
        self.assertEqual((water.tag_ids.name, water.user_ids, water.event_when), ("Stock", self.dana, "The day before: Spring open house"))
        self.assertIn("In the morning nobody has the time.", water.description)
        self.assertEqual(event.with_user(self.dana).plan_says, "0 of 40 done")
        self.assertTrue(plan.type_ids, "The columns of Odoo's own board are there")

    def test_what_you_see_first_is_what_you_get(self):
        event = self.make_event(ahead=33)
        seen = self.Plan.preview(event.id, "checklist", self.house.id)
        made = self.Plan.make(event.id, "checklist", self.house.id)
        self.assertTrue(seen["squeezed"])
        self.assertEqual([(task["name"], task["date"], task["when"]) for task in seen["tasks"]],
                         [(task["name"], task["date"], task["when"]) for task in made["tasks"]])

    def test_less_time_than_the_list_likes(self):
        for ahead in (30, 21, 9, 4, 2, 1, 0):
            event = self.make_event(ahead=ahead, name=f"In {ahead} days", start="23:00", hours=1)
            self.Plan.make(event.id, "checklist", self.house.id)
            days, wanted = self.dates(event), {line.name: line.offset for line in self.house.line_ids}
            self.assertGreaterEqual(min(days.values()), -ahead, "Nothing is late from the start")
            self.assertEqual(min(days.values()), -ahead, "The first task is for today")
            keep = min(7, ahead // 2)
            for name, day in days.items():
                if wanted[name] >= -max(keep, 1) and ahead:
                    self.assertEqual(day, wanted[name], f"The last days stay as they are: {name}, {ahead} days ahead")
            inorder = sorted(wanted, key=wanted.get)
            self.assertEqual([days[name] for name in inorder], sorted(days.values()), "Nothing overtakes")

    def test_an_event_that_is_over_keeps_the_plain_days(self):
        event = self.make_event(ahead=-20)
        self.Plan.make(event.id, "checklist", self.house.id)
        self.assertEqual(min(self.dates(event).values()), -56)

    def test_only_one_plan(self):
        event = self.make_event()
        self.Plan.make(event.id)
        with self.assertRaisesRegex(UserError, "already has a plan"):
            self.Plan.make(event.id, "checklist", self.house.id)
        with mute_logger("odoo.sql_db"), self.assertRaises((UniqueViolation, ValidationError)), self.cr.savepoint():
            self.env["project.project"].create({"name": "At the same moment", "event_id": event.id}).flush_recordset()

    def test_one_message_and_not_forty(self):
        checklist = self.small_list(Early={"user_id": self.owen.id}, Close={"user_id": self.owen.id}, Day={"user_id": self.lena.id})
        event = self.make_event()
        self.Plan.make(event.id, "checklist", checklist.id)
        told = self.env["mail.notification"].search([("res_partner_id", "in", (self.owen | self.lena | self.dana).partner_id.ids)])
        self.assertEqual({notice.res_partner_id: notice.mail_message_id.subject for notice in told},
                         {self.owen.partner_id: "Your tasks for Spring open house", self.lena.partner_id: "Your tasks for Spring open house"},
                         "One each, and none for whoever made the plan")
        self.assertEqual(len(told), 2)
        self.assertIn("2 tasks for Spring open house are yours.", told.filtered(lambda one: one.res_partner_id == self.owen.partner_id).mail_message_id.body)

    def test_names_of_people_and_events_stay_text(self):
        event = self.make_event(name="<b>Fair</b>")
        self.Plan.make(event.id, "checklist", self.small_list(Early={"user_id": self.owen.id, "name": "<img src=x>", "hint": "<script>alert(1)</script>"}).id)
        body = self.env["mail.message"].search([("model", "=", "project.task"), ("subject", "ilike", "Your tasks")], limit=1).body
        self.assertNotIn("<img", body)
        self.assertNotIn("<b>Fair", body)
        shown = self.Plan.load(event.id)["tasks"][0]
        self.assertEqual((shown["name"], shown["hint"]), ("<img src=x>", "<script>alert(1)</script>"), "As text, on a page that never takes it for HTML")

    def test_like_last_time(self):
        last = self.make_event(ahead=-300, name="Spring Open House 2026")
        self.Plan.make(last.id, "checklist", self.small_list().id)
        tasks = last._plan().task_ids
        tasks.filtered(lambda task: task.name == "Early").write({"state": "1_done", "user_ids": self.owen})
        tasks.filtered(lambda task: task.name == "Close").state = "1_canceled"
        band = self.env["event.plan.partner"].create({"event_id": last.id, "name": "Band", "state": "agreed", "phone": "555-0118", "follow_up": "2026-01-02"})
        self.env["event.plan.cost"].create([{"event_id": last.id, "name": "Band", "planned": 300, "real": 340, "paid": True, "partner_id": band.id},
                                            {"event_id": last.id, "name": "Tent", "planned": 200}])
        day = local(last.date_begin, CHICAGO).date()
        self.line(last, f"{day} 09:15", "Coffee", 30, team_only=True)
        event = self.make_event()
        choices = self.Plan.choices(event.id)
        self.assertEqual([(one["name"], one["same"]) for one in choices["earlier"]], [("Spring Open House 2026", True)])
        self.assertEqual(self.Plan.preview(event.id, "event", last.id)["brings"],
                         ['One partner, back to "To ask"', "2 lines in the budget, with what they really were", "One line for the day"])
        self.Plan.make(event.id, "event", last.id)
        self.assertEqual(self.dates(event), {"Early": -10, "Day": 0, "After": 3}, "What was called off last time doesn't come back")
        self.assertEqual(event._plan().task_ids.mapped("state"), ["01_in_progress"] * 3)
        self.assertEqual(event._plan().task_ids.filtered(lambda task: task.name == "Early").user_ids, self.owen)
        partner = event.sudo().plan_partner_ids
        self.assertEqual((partner.name, partner.state, partner.phone, partner.follow_up), ("Band", "ask", "555-0118", False))
        self.assertEqual([(line.name, line.planned, line.real, line.paid) for line in event.sudo().plan_cost_ids],
                         [("Band", 340, 0, False), ("Tent", 200, 0, False)])
        self.assertEqual(event.sudo().plan_cost_ids[0].partner_id, partner, "The one of this event, not the one from last time")
        self.assertEqual(self.lines(event), [(f"{local(event.date_begin, CHICAGO):%m-%d} 09:15", 30, "Coffee")])
        self.assertEqual((last.sudo().plan_partner_ids, len(last._plan().task_ids)), (band, 4), "Last time stays as it was")

    def test_only_what_is_over_is_last_time(self):
        for ahead, name in ((-400, "Old"), (-40, "Lately"), (20, "Coming")):
            self.Plan.make(self.make_event(ahead=ahead, name=name).id)
        gone = self.make_event(ahead=-30, name="Called off")
        self.Plan.make(gone.id)
        gone.kanban_state = "cancel"
        self.assertEqual([one["name"] for one in self.Plan.choices(self.make_event().id)["earlier"]], ["Lately", "Old"])


@tagged("post_install", "-at_install")
class TestMoving(PlanCase):

    def setUp(self):
        super().setUp()
        self.event = self.make_event()
        self.event.write({"date_begin": self.at("2027-03-06 10:00"), "date_end": self.at("2027-03-06 16:00")})
        self.Plan.make(self.event.id, "checklist", self.small_list().id)
        # A made-up today would need the clock of the database, so the days are set by hand here.
        for task, day in zip(self.event._plan().task_ids.sorted("sequence"), ("2027-02-24", "2027-03-04", "2027-03-06", "2027-03-09")):
            task.date_deadline = self.at(f"{day} 17:00")
        self.line(self.event, "2027-03-06 08:00", "Crew arrives")
        self.line(self.event, "2027-03-06 10:00", "Doors open", 30)

    def due(self):
        return {task.name: f"{local(task.date_deadline, CHICAGO):%m-%d %H:%M}" for task in self.event._plan().task_ids}

    def test_what_is_open_moves_and_what_is_done_stays(self):
        self.event._plan().task_ids.filtered(lambda task: task.name == "Early").state = "1_done"
        self.Plan.move(self.event.id, "2027-03-20T11:00")
        self.assertEqual(self.due(), {"Early": "02-24 17:00", "Close": "03-18 17:00", "Day": "03-20 17:00", "After": "03-23 17:00"},
                         "At five also after the clocks changed")
        self.assertEqual(self.lines(self.event), [("03-20 09:00", 0, "Crew arrives"), ("03-20 11:00", 30, "Doors open")])
        self.assertEqual(self.event.date_end, self.at("2027-03-20 17:00"), "As long as before")
        self.assertIn("The event moved to Saturday, March 20, 2027, and 3 open tasks with it.", self.event._plan().message_ids[0].body)

    def test_there_and_back_again(self):
        before = self.due(), self.lines(self.event)
        for begin in ("2026-12-01T10:00", "2027-11-07T18:30", "2027-03-06T10:00"):
            self.Plan.move(self.event.id, begin)
        self.assertEqual((self.due(), self.lines(self.event)), before)

    def test_moving_it_on_the_form_of_odoo_does_the_same_and_says_so_before(self):
        self.env["event.plan.partner"].create({"event_id": self.event.id, "name": "Band", "state": "agreed"})
        with mute_logger("odoo.tests.form.onchange"), Form(self.event.with_user(self.dana)) as form:
            form.date_begin, form.date_end = self.at("2027-03-13 10:00"), self.at("2027-03-13 16:00")
            self.assertEqual(self.due()["Day"], "03-06 17:00", "Nothing before it is saved")
        self.assertEqual(self.due()["Day"], "03-13 17:00")
        says = self.event.with_user(self.dana).onchange({"date_begin": "2027-03-20 15:00:00"}, ["date_begin"], {"date_begin": {}})["warning"]
        self.assertEqual(says["title"], "The plan moves along")
        self.assertEqual(says["message"], "4 open tasks move: 7 days later. The timeline of the day moves along. One partner agreed to the old day: call them.")

    def test_says_when_something_would_be_late(self):
        event = self.make_event()  # in ten weeks, whenever this runs
        self.Plan.make(event.id, "checklist", self.small_list().id)
        for days, late in ((5, "One of them should have been done before today."), (1, "2 of them should have been done before today.")):
            soon = (today_in(CHICAGO) + timedelta(days=days)).isoformat()
            self.assertIn(late, self.Plan.move_says(event.id, soon + "T10:00"))
        self.assertEqual(self.Plan.move_says(self.event.id, "2027-03-06T10:00"), [], "The same day says nothing")
        self.assertEqual(self.Plan.move_says(self.event.id, "2027-03-06T10:30"), ["The timeline of the day moves along."])

    def test_a_new_hour_on_the_same_day_leaves_the_tasks(self):
        self.Plan.move(self.event.id, "2027-03-06T18:00")
        self.assertEqual(self.due()["Close"], "03-04 17:00")
        self.assertEqual(self.lines(self.event)[0], ("03-06 16:00", 0, "Crew arrives"))

    def test_another_time_zone_afterwards(self):
        """Five in the afternoon in Chicago is midnight in Berlin. Nothing gets a day closer because of that."""
        berlin, moments = ZoneInfo("Europe/Berlin"), self.event.sudo().plan_moment_ids
        before = moments.mapped("start")
        self.event.with_user(self.dana).write({"date_tz": "Europe/Berlin"})
        self.assertEqual({task.name: (task._days_from_event(), local(task.date_deadline, berlin).time()) for task in self.event._plan().task_ids},
                         {"Early": (-10, time(17)), "Close": (-2, time(17)), "Day": (0, time(17)), "After": (3, time(17))})
        self.assertEqual(moments.mapped("start"), before, "The day itself is the same")
        self.event.write({"date_tz": "America/Chicago", "date_begin": self.at("2027-03-13 10:00"), "date_end": self.at("2027-03-13 16:00")})
        self.assertEqual(self.due(), {"Early": "03-03 17:00", "Close": "03-11 17:00", "Day": "03-13 17:00", "After": "03-16 17:00"})
        self.assertEqual(self.lines(self.event), [("03-13 08:00", 0, "Crew arrives"), ("03-13 10:00", 30, "Doors open")])

    def test_a_task_without_a_day_stays_without(self):
        task = self.env["project.task"].create({"name": "Some day", "project_id": self.event._plan().id})
        self.Plan.move(self.event.id, "2027-03-13T10:00")
        self.assertFalse(task.date_deadline)
        shown = next(one for one in self.Plan.load(self.event.id)["tasks"] if one["id"] == task.id)
        self.assertEqual((shown["group"], shown["when"]), ("none", "No date"))

    def test_nonsense_is_refused(self):
        for wrong in ("", "tomorrow", None, "2027-13-40T10:00"):
            with self.assertRaises(UserError):
                self.Plan.move(self.event.id, wrong)


@tagged("post_install", "-at_install")
class TestTasks(PlanCase):

    def setUp(self):
        super().setUp()
        self.event = self.make_event()
        self.Plan.make(self.event.id, "checklist", self.small_list().id)
        self.task = self.event._plan().task_ids.filtered(lambda task: task.name == "Close")

    def test_ticking(self):
        data = self.Plan.tick(self.task.id, True)
        self.assertEqual((self.task.state, data["counts"]["done"]), ("1_done", 1))
        self.Plan.tick(self.task.id, True)
        self.assertEqual(self.task.state, "1_done", "A second tap leaves it done")
        self.Plan.tick(self.task.id, False)
        self.assertEqual(self.task.state, "01_in_progress")

    def test_changing_a_task_keeps_what_the_page_does_not_show(self):
        exact = self.task.date_deadline - timedelta(hours=8)
        self.task.write({"date_deadline": exact, "user_ids": (self.owen | self.lena).ids, "description": "<p>Long <b>text</b></p>"})
        shown = next(one for one in self.Plan.load(self.event.id)["tasks"] if one["id"] == self.task.id)
        same = {"name": "Closer", "days": shown["days"], "user": shown["people"][0]["id"], "area": False, "hint": shown["hint"]}
        self.Plan.save_task(self.event.id, self.task.id, same)
        self.assertEqual((self.task.name, self.task.date_deadline, self.task.user_ids), ("Closer", exact, self.owen | self.lena))
        self.assertIn("<b>text</b>", self.task.description, "Letters in bold survive, too")
        self.task.description = "<p>Long text</p>"
        self.Plan.save_task(self.event.id, self.task.id, dict(same, days=-5, user=self.dana.id, new_area="Lights", area=False, hint="Short"))
        self.assertEqual((self.task._days_from_event(), self.task.user_ids, self.task.tag_ids.name, str(self.task.description)),
                         (-5, self.dana, "Lights", "<p>Short</p>"))
        self.assertEqual(self.env["mail.notification"].search_count([("res_partner_id", "=", self.owen.partner_id.id)]), 1, "Odoo tells whoever gets a task")

    def test_a_long_note_is_not_cut_when_the_task_is_changed(self):
        """A description longer than the dialog shows is left whole, even when the shortened hint comes back and only the name changes."""
        self.task.description = "<p>" + ("Line. " * 80) + "</p>"  # about 480 letters
        shown = next(one for one in self.Plan.load(self.event.id)["tasks"] if one["id"] == self.task.id)
        self.assertFalse(shown["hint_simple"], "too long to edit safely in the dialog")
        self.Plan.save_task(self.event.id, self.task.id, {"name": "Closer", "days": shown["days"], "user": False, "area": False, "hint": shown["hint"]})
        self.assertEqual(self.task.name, "Closer")
        self.assertGreater(len(html2plaintext(self.task.description).strip()), 400, "the whole note is still there")

    def test_a_bad_link_key_is_just_not_found(self):
        """A key that isn't shaped like a key — too short, odd characters, a null byte — is turned away, never a 500 from the database."""
        Link = self.env["event.plan.link"].sudo()
        for bad in ("short", "has spaces in it twentyplus", "with\x00a\x00null\x00byte\x00here", "x" * 25):
            self.assertFalse(Link._find_event(bad), f"{bad!r} finds nothing and doesn't raise")

    def test_adding_and_deleting(self):
        data = self.Plan.save_task(self.event.id, False, {"name": "  New   one ", "days": "4", "hint": "a < b", "user": self.lena.id})
        task = next(one for one in data["tasks"] if one["name"] == "New one")
        self.assertEqual((task["when"], task["hint"], task["people"], task["group"]),
                         ("4 days after", "a < b", [{"id": self.lena.id, "name": "Lena Marsh"}], "after"))
        self.assertEqual(self.Plan.remove_task(task["id"])["counts"]["all"], 4)
        for wrong in ({"name": " ", "days": 1}, {"name": "x", "days": "soon"}, {"name": "x", "days": 5000}):
            with self.assertRaises(UserError):
                self.Plan.save_task(self.event.id, False, wrong)

    def test_a_task_of_another_event_is_not_changed_from_here(self):
        other = self.make_event(name="Other")
        self.Plan.make(other.id)
        with self.assertRaisesRegex(UserError, "another event"):
            self.Plan.save_task(other.id, self.task.id, {"name": "Mine now", "days": 0})
        private = self.env["project.task"].with_user(self.dana).create({"name": "Private", "user_ids": self.dana.ids})
        with self.assertRaisesRegex(UserError, "doesn't belong to an event"):
            self.Plan.tick(private.id, True)

    def test_a_task_that_was_split_is_still_one(self):
        half = self.env["project.task"].create({
            "name": "Half of it", "parent_id": self.task.id, "project_id": self.event._plan().id, "date_deadline": self.task.date_deadline})
        self.assertEqual([task["name"] for task in self.Plan.load(self.event.id)["tasks"]], ["Early", "Close", "Day", "After"])
        self.assertEqual(self.event.with_user(self.dana).plan_says, "0 of 4 done")
        self.assertEqual(next(card for card in self.overview()["events"] if card["id"] == self.event.id)["all"], 4)
        self.event.write({"date_begin": self.event.date_begin + timedelta(days=7), "date_end": self.event.date_end + timedelta(days=7)})
        self.assertEqual((half.date_deadline, half._days_from_event()), (self.task.date_deadline, -2), "It moves with the task it belongs to")

    def test_headings(self):
        event = self.make_event(ahead=40, name="Headings")
        self.Plan.make(event.id)
        for name, days in (("late", -45), ("today", -40), ("week", -34), ("next", -33), ("next2", -27), ("month", -26), ("day", 0), ("after", 1)):
            self.Plan.save_task(event.id, False, {"name": name, "days": days})
        groups = {task["name"]: task["group"] for task in self.Plan.load(event.id)["tasks"]}
        self.assertEqual({name: groups[name] for name in ("late", "today", "week", "next", "next2", "day", "after")},
                         {"late": "late", "today": "today", "week": "week", "next": "next", "next2": "next", "day": "day", "after": "after"})
        self.assertRegex(groups["month"], r"^\d{4}-\d\d$")
        self.Plan.tick(next(task["id"] for task in self.Plan.load(event.id)["tasks"] if task["name"] == "late"), True)
        self.assertEqual(self.Plan.load(event.id)["counts"]["late"], 0)


@tagged("post_install", "-at_install")
class TestWhatHappensToTheEvent(PlanCase):

    def setUp(self):
        super().setUp()
        self.event = self.make_event()
        self.Plan.make(self.event.id, "checklist", self.small_list().id)
        self.plan, self.tasks = self.event._plan(), self.event._plan().task_ids
        self.env["event.plan.partner"].create({"event_id": self.event.id, "name": "Band"})
        self.env["event.plan.cost"].create({"event_id": self.event.id, "name": "Tent", "planned": 100})
        self.Plan.fill_day(self.event.id, "checklist", self.house.id)
        self.Plan.new_link(self.event.id)

    def test_copied(self):
        copy = self.event.copy()
        self.assertFalse(copy.sudo().plan_ids | copy.sudo().plan_ids.task_ids.project_id)
        self.assertFalse(copy.sudo().plan_partner_ids)
        self.assertFalse(copy.sudo().plan_cost_ids)
        self.assertFalse(copy.sudo().plan_moment_ids)
        self.assertFalse(self.Plan.load(copy.id)["day"]["link"], "A link belongs to one event")
        self.assertEqual(self.event._plan(), self.plan)
        self.assertFalse(self.plan.sudo().copy().event_id, "And a copy of the project is no second plan")

    def test_cancelled(self):
        self.tasks[0].state = "1_done"
        self.event.kanban_state = "cancel"
        self.assertEqual(self.tasks.mapped("state"), ["1_done"] + ["01_in_progress"] * 3, "Nothing by itself")
        self.assertTrue(self.Plan.load(self.event.id)["event"]["cancelled"])
        self.assertFalse([line for line in self.overview()["due"] if line["event_id"] == self.event.id])
        self.Plan.call_off(self.event.id)
        self.assertEqual(self.tasks.mapped("state"), ["1_done"] + ["1_canceled"] * 3)
        self.assertEqual(self.Plan._for_everybody(self.event)["lines"], [])

    def test_archived_and_back(self):
        self.event.active = False
        self.assertFalse(self.plan.active)
        self.assertFalse(self.env["project.task"].search([("id", "in", self.tasks.ids)]), "Off everybody's list")
        self.event.active = True
        self.assertTrue(self.plan.active and all(self.tasks.mapped("active")))

    def test_plan_in_the_archive_comes_back(self):
        self.plan.sudo().action_archive()
        self.assertTrue(self.Plan.load(self.event.id)["in_archive"])
        self.assertEqual(self.Plan.bring_back(self.event.id)["plan"], self.plan.id)

    def test_deleted(self):
        names = self.tasks.mapped("name")
        self.event.with_user(self.eva).unlink()
        self.plan, self.tasks = self.plan.sudo(), self.tasks.sudo()
        self.assertTrue(self.plan.exists() and not self.plan.active and not self.plan.event_id)
        self.assertEqual(self.tasks.exists().mapped("name"), names, "Nobody loses what was written down in a task")
        self.assertIn("was deleted", self.plan.message_ids[0].body)
        for model in ("partner", "cost", "moment", "link"):
            self.assertFalse(self.env["event.plan." + model].search([]))

    def test_the_project_deleted(self):
        self.plan.sudo().unlink()
        self.assertFalse(self.Plan.load(self.event.id)["plan"])
        self.assertEqual(len(self.event.sudo().plan_partner_ids), 1)
        self.assertTrue(self.Plan.make(self.event.id)["plan"])


@tagged("post_install", "-at_install")
class TestMoneyAndPartners(PlanCase):

    def setUp(self):
        super().setUp()
        self.event = self.make_event()
        self.costs = self.env["event.plan.cost"].with_user(self.dana)

    def budget(self):
        return self.Plan.load(self.event.id)["budget"]

    def test_one_line_that_says_how_it_stands(self):
        self.assertEqual((self.budget()["says"], self.budget()["compare"], self.budget()["short"]), ("", "", ""))
        tent = self.costs.create({"event_id": self.event.id, "name": "Tent", "planned": 400})
        self.assertEqual((self.budget()["says"], self.budget()["compare"], self.budget()["to_pay"]),
                         ("As it looks today, this event costs you $400.", "Exactly as planned.", "$400"))
        tent.real = 430.5
        self.assertEqual((self.budget()["says"], self.budget()["compare"]), ("As it looks today, this event costs you $430.50.", "$30.50 more than planned."))
        tent.paid = True
        self.assertEqual((tent.real, self.budget()["to_pay"], self.budget()["short"]), (430.5, "", "\N{MINUS SIGN} $430.50"), "What was typed stays")
        tickets = self.costs.create({"event_id": self.event.id, "name": "Tickets", "kind": "income", "planned": 1000})
        self.assertEqual((self.budget()["says"], self.budget()["compare"], self.budget()["to_come"]),
                         ("As it looks today, this event leaves you $569.50.", "$30.50 less than planned.", "$1,000"))
        tickets.write({"real": 1100, "paid": True})
        self.assertEqual((self.budget()["compare"], self.budget()["short"]), ("$69.50 more than planned.", "+ $669.50"))

    def test_paid_means_as_planned(self):
        band = self.costs.create({"event_id": self.event.id, "name": "Band", "planned": 300})
        self.Plan.pay(band.id, True)
        self.assertEqual((band.real, band.paid), (300, True))
        band.real = 0
        self.assertEqual((band._counts(), self.budget()["compare"], self.budget()["short"]), (0, "$300 less than planned.", "$0"), "They played for free")
        self.assertEqual(self.costs.create({"event_id": self.event.id, "name": "Permit", "planned": 45, "paid": True}).real, 45)

    def test_paid_from_the_form_with_an_empty_amount(self):
        """The budget form always sends the real amount, 0 when it's left blank. A paid line with a blank amount still counts as planned."""
        permit = self.costs.create({"event_id": self.event.id, "name": "Permit", "planned": 45, "real": 0, "paid": True})
        self.assertEqual((permit.real, permit._counts()), (45, 45))
        tent = self.costs.create({"event_id": self.event.id, "name": "Tent", "planned": 100})
        tent.write({"paid": True, "real": 0})
        self.assertEqual((tent.real, tent._counts()), (100, 100))

    def test_a_line_cannot_be_moved_into_another_company(self):
        """A budget line may only sit on an event the person can change, never be pushed into another company's event from the outside."""
        other = self.env["res.company"].create({"name": "Other Co"})
        begin = self.event.date_begin
        theirs = self.env["event.event"].sudo().create({"name": "Theirs", "company_id": other.id, "date_begin": begin, "date_end": begin + timedelta(hours=2)})
        tent = self.costs.create({"event_id": self.event.id, "name": "Tent", "planned": 100})
        with self.assertRaises(AccessError):
            tent.write({"event_id": theirs.id})
        self.assertEqual(tent.event_id, self.event, "it stayed on the event it belongs to")

    def test_amounts_are_not_below_zero(self):
        with self.assertRaises(CheckViolation), mute_logger("odoo.sql_db"):
            self.costs.create({"event_id": self.event.id, "name": "Wrong", "planned": -5}).flush_recordset()

    def test_a_partner_of_another_event(self):
        other = self.env["event.plan.partner"].create({"event_id": self.make_event(name="Other").id, "name": "Band"})
        with self.assertRaises(ValidationError):
            self.costs.create({"event_id": self.event.id, "name": "Band", "partner_id": other.id})

    def test_whom_to_get_back_to(self):
        today = today_in(CHICAGO)
        partners = self.env["event.plan.partner"].create([
            {"event_id": self.event.id, "name": name, "state": state, "follow_up": today + timedelta(days=days), "person": "Tilly", "phone": "555-0153"}
            for name, state, days in (("Flowers", "asked", 0), ("Printer", "ask", 13), ("Bank", "asked", 15), ("Band", "agreed", 0), ("Farm", "no", 0))])
        due = {one["name"]: one["due"] for one in self.Plan.load(self.event.id)["partners"]}
        self.assertEqual(due, {"Flowers": True, "Printer": False, "Bank": False, "Band": False, "Farm": False})
        lines = [(line["name"], line["when"]) for line in self.overview()["due"] if line["event_id"] == self.event.id]
        self.assertEqual(lines, [("Get back to Flowers", "Tilly · 555-0153"), ("Get back to Printer", "Tilly · 555-0153")])
        self.assertEqual(len(partners), 5)


@tagged("post_install", "-at_install")
class TestOverview(PlanCase):

    def test_all_events_on_one_page(self):
        near, far, bare = self.make_event(ahead=9, name="Near"), self.make_event(ahead=60, name="Far"), self.make_event(ahead=3, name="Bare")
        over, done = self.make_event(ahead=-5, name="Over"), self.make_event(ahead=-6, name="All done")
        for event in (near, far, over, done):
            self.Plan.make(event.id, "checklist", self.small_list().id)
        done._plan().task_ids.state = "1_done"
        near._plan().task_ids.filtered(lambda task: task.name == "Early").date_deadline = datetime.now() - timedelta(days=1)
        page = self.with_mine(self.overview(), near | far | bare | over | done)
        self.assertEqual([(card["name"], card["days"], card["plan"], card["late"]) for card in page["events"]],
                         [("Over", -5, True, 4), ("Bare", 3, False, 0), ("Near", 9, True, 1), ("Far", 60, True, 0)], "What is over and done has left the page")
        self.assertEqual([(line["event"], line["name"], line["late"]) for line in page["due"] if line["event"] != "Over"],
                         [("Near", "Early", True), ("Near", "Close", False), ("Near", "Day", False), ("Near", "After", False)])

    def with_mine(self, page, events):
        return dict(page, events=[card for card in page["events"] if card["id"] in events.ids],
                    due=[line for line in page["due"] if line["event_id"] in events.ids])

    def test_three_hundred_events(self):
        day = datetime.now().replace(microsecond=0) + timedelta(days=5)
        events = self.env["event.event"].create([{
            "name": f"Event {number}", "date_begin": day, "date_end": day + timedelta(hours=2), "date_tz": "America/Chicago"} for number in range(300)])
        projects = self.env["project.project"].with_context(tracking_disable=True).create([{"name": event.name, "event_id": event.id} for event in events])
        self.env["project.task"].with_context(tracking_disable=True, mail_auto_subscribe_no_notify=True).create([{
            "name": f"Task {number}", "project_id": project.id, "date_deadline": day, "user_ids": [Command.link(self.dana.id)],
        } for project in projects for number in range(3)])
        self.env.flush_all()
        self.env.invalidate_all()
        with self.assertQueryCount(__system__=120, dana=120):
            page = self.overview()
        self.assertEqual(len(page["events"]), 80)
        self.assertGreaterEqual(page["more"], 220)
        self.assertGreaterEqual(len(page["due"]), 900)
