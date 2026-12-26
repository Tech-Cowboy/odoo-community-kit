from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, freeze_time, new_test_user, tagged

from odoo.addons.bridge_base.tests.company import check_companies

NAMES = {1: "Garden visit", 2: "Workshop", 3: "Job interview"}


class Enterprise:
    """A stand-in for Enterprise: just enough of its API, without a network."""

    def __init__(self):
        self.events, self.asked, self.writes, self.last = {}, [], [], 100
        self.people = {5: {"id": 5, "phone": "(555) 555-0141", "email": "nora@juniperlane.example"}}
        self.answers = []

    def book(self, start, **values):
        self.last += 1
        self.events[self.last] = {
            "id": self.last, "name": "Nora - Garden visit Booking", "active": True, "start": str(start), "stop": str(start + timedelta(hours=1)), "location": False,
            "effective_privacy": "public", "appointment_type_id": 1, "appointment_status": "booked", "appointment_booker_id": [5, "Nora"], "appointment_resource_ids": [9],
            "total_capacity_reserved": 1, **values}
        return self.last

    def matches(self, row, domain):
        tests = {"=": lambda a, b: a == b, ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b, "in": lambda a, b: a in b}
        return all(tests[how](row[name], value) for name, how, value in domain)

    def __call__(self, _self, model, method, **values):
        self.asked.append(model)
        if model == "appointment.type":
            return [{"id": 1, "name": NAMES[1]}, {"id": 2, "name": NAMES[2]}]
        if model == "res.partner":
            return [self.people[number] for number in values["domain"][0][2]]
        if model == "appointment.resource":
            return [{"id": 9, "name": "Design desk"}]
        if model == "appointment.answer.input":
            return [row for row in self.answers if row["calendar_event_id"][0] in values["domain"][0][2]]
        if method == "formatted_read_group":
            return [{"appointment_type_id": [number, NAMES[number]]} for number in {row["appointment_type_id"] for row in self.events.values()}]
        if method == "write":
            self.writes.append(values["vals"])
            return [self.events[number].update(values["vals"], active=True) for number in values["ids"]]  # as over there: marking revives
        rows = [row for row in self.events.values() if self.matches(row, values["domain"])]
        return [{**row, "appointment_type_id": [row["appointment_type_id"], NAMES[row["appointment_type_id"]]]} for row in rows]


@tagged("post_install", "-at_install")
class TestBookings(TransactionCase):

    def setUp(self):
        super().setUp()
        self.there = ask = Enterprise()
        self.startPatcher(patch.object(self.registry["staff.bridge.enterprise"], "_ask", lambda *args, **values: ask(*args, **values)))
        self.bookings, self.jobs, self.kinds = self.env["staff.booking"], self.env["staff.bridge.job"], self.env["staff.booking.type"]
        self.jobs.search([]).unlink()
        self.kinds.search([]).unlink()
        self.kinds._bridge_learn()
        self.visit = self.kinds.search([("bridge_type", "=", 1)])
        self.visit.write({"show": True, "with_contact": True, "with_answers": True})
        self.run_queue()
        self.now = fields.Datetime.now().replace(microsecond=0)
        self.staff = new_test_user(self.env, "booking_staff", groups="base.group_user", tz="America/Chicago")

    def run_queue(self):
        for job in self.jobs.search([("state", "=", "waiting")], order="id"):
            job._run()
            self.assertEqual(job.state, "done", job.result)

    def arrive(self, start=None, **values):
        event = self.there.book(start or self.now, **values)
        self.jobs._add_work("in", "booking", event)
        self.run_queue()
        return event, self.bookings.search([("bridge_event", "=", event)])

    def change(self, event, **values):
        self.there.events[event].update(values)
        self.jobs._add_work("in", "booking", event)
        self.run_queue()

    def test_check_in_goes_back_as_one_word(self):
        event, booking = self.arrive()
        self.assertEqual((booking.name, booking.place, booking.phone, booking.status), ("Nora", "Design desk", "(555) 555-0141", "booked"))
        booking.employee_ids = self.env["hr.employee"].create({"name": "Owen"})
        booking.note = "Bring the plant list"
        self.run_queue()
        self.assertFalse(self.there.writes, "Who looks after it stays here")
        booking.with_user(self.staff).action_arrived()
        self.assertEqual(booking.marked_by_id, self.staff)
        self.run_queue()
        booking.with_user(self.staff).action_undo()
        booking.with_user(self.staff).action_no_show()
        self.run_queue()
        self.assertEqual(self.there.writes, [{"appointment_status": "attended"}, {"appointment_status": "no_show"}])
        self.assertEqual(self.bookings._bridge_compare(), 0)

    def test_undo_goes_back_to_what_it_was(self):
        event, booking = self.arrive(appointment_status="request")
        mine = booking.with_user(self.staff)
        mine.action_arrived()
        self.run_queue()
        mine.action_no_show()
        mine.action_undo()
        self.assertEqual((booking.status, booking.marked_by_id, booking.marked_at), ("request", self.env["res.users"], False))
        self.run_queue()
        self.assertEqual((self.there.events[event]["appointment_status"], self.bookings._bridge_compare()), ("request", 0))
        # Confirmed there while it was marked and taken back here: that stays
        mine.action_arrived()
        mine.action_undo()
        self.there.events[event]["appointment_status"] = "booked"
        self.run_queue()
        self.assertEqual((self.there.events[event]["appointment_status"], self.bookings._bridge_compare()), ("booked", 1))
        self.run_queue()
        self.assertEqual(booking.status, "booked")

    def test_only_what_is_ticked(self):
        self.assertFalse(self.arrive(appointment_type_id=3)[1])
        self.assertFalse(self.arrive(effective_privacy="private", name="Busy")[1])
        self.visit.write({"with_contact": False, "with_answers": False})
        self.run_queue()
        self.there.asked.clear()
        _event, booking = self.arrive()
        self.assertFalse(booking.phone or booking.email or booking.answers)
        self.assertFalse({"res.partner", "appointment.answer.input"} & set(self.there.asked), "Not even asked for")
        self.visit.show = False
        self.assertFalse(booking.exists(), "Gone at once, also without Enterprise")

    def test_kinds_are_learned(self):
        self.there.book(self.now, appointment_type_id=3)
        self.kinds._bridge_learn()
        self.kinds._bridge_learn()
        self.assertEqual(self.kinds.search([]).mapped("name"), ["Garden visit", "Job interview", "Workshop"])
        self.assertFalse(self.kinds.search([("bridge_type", "=", 3)]).show)

    def test_answers(self):
        event = self.there.book(self.now)
        line = {"calendar_event_id": [event, ""], "question_id": [1, "Which plants?"], "question_type": "checkbox", "value_answer_id": [1, "Ferns"], "value_text_box": False}
        self.there.answers = [line, {**line, "value_answer_id": [2, "Roses"]}, {**line, "question_id": [2, "Phone number"], "question_type": "phone", "value_answer_id": False, "value_text_box": "1"}]
        self.jobs._add_work("in", "booking", event)
        self.run_queue()
        self.assertEqual(self.bookings.search([("bridge_event", "=", event)]).answers, "Which plants? Ferns, Roses")

    def test_changes_there(self):
        event, booking = self.arrive()
        later = self.now + timedelta(days=3)
        self.change(event, start=str(later), stop=str(later + timedelta(hours=1)))
        self.assertEqual(booking.start, later)
        self.change(event, appointment_status="attended")
        self.assertEqual(booking.status, "attended")
        self.change(event, appointment_status="cancelled", active=False)
        self.assertEqual(booking.status, "cancelled")
        self.change(event, appointment_status="booked", active=True)
        self.assertEqual(booking.status, "booked")
        del self.there.events[event]
        self.assertEqual(self.bookings._bridge_compare(), 1)
        self.run_queue()
        self.assertFalse(booking.exists())

    def test_both_sides_mark(self):
        event, booking = self.arrive()
        booking.action_arrived()
        self.there.events[event]["appointment_status"] = "no_show"
        self.jobs._add_work("in", "booking", event)
        for job in self.jobs.search([("state", "=", "waiting"), ("direction", "=", "in")]):
            job._run()
        self.assertEqual(booking.status, "attended", "Whoever marked it here saw the customer")
        self.run_queue()
        self.assertEqual(self.there.events[event]["appointment_status"], "attended")

    def test_a_cancelled_booking_stays_cancelled(self):
        event, booking = self.arrive()
        booking.action_arrived()
        self.there.events[event].update(appointment_status="cancelled", active=False)
        self.run_queue()
        self.run_queue()
        self.assertFalse(self.there.writes)
        self.assertEqual((booking.status, self.there.events[event]["active"]), ("cancelled", False))
        with self.assertRaises(UserError):
            booking.action_arrived()

    def test_missed_in_both_directions(self):
        event = self.there.book(self.now)
        self.assertEqual(self.bookings._bridge_compare(), 1)
        self.run_queue()
        booking = self.bookings.search([("bridge_event", "=", event)])
        booking.action_arrived()
        self.jobs.search([("state", "=", "waiting")]).unlink()
        self.assertEqual(self.bookings._bridge_compare(), 1)
        self.run_queue()
        self.assertEqual(self.there.events[event]["appointment_status"], "attended")

    def test_many_missing_at_once_are_kept(self):
        for _ in range(21):
            self.arrive()
        self.there.events.clear()
        self.bookings._bridge_compare()
        self.bookings._bridge_compare()
        self.assertEqual(self.bookings.search_count([]), 21)
        self.assertEqual(self.jobs.search_count([("state", "=", "failed")]), 1)

    def test_rights(self):
        _event, booking = self.arrive()
        with self.assertRaises(AccessError):
            booking.with_user(self.staff).write({"status": "attended"})
        with self.assertRaises(AccessError):
            self.visit.with_user(self.staff).show = False
        with self.assertRaises(AccessError):
            self.kinds.with_user(self.staff).action_learn()
        outside = new_test_user(self.env, "booking_outside", groups="base.group_portal")
        with self.assertRaises(AccessError):
            booking.with_user(outside).action_arrived()
        manager = new_test_user(self.env, "booking_manager", groups="hr.group_hr_user")
        booking.with_user(manager).note = "Bring the plant list"
        for record, name in ((booking, "bridge_event"), (self.visit, "bridge_type")):  # which one it is over there, only the bridge says
            with self.assertRaises(AccessError):
                record.with_user(manager).write({name: 7})

    def test_another_company_sees_nothing(self):
        check_companies(self, self.arrive()[1])

    def test_nor_what_can_be_booked(self):
        check_companies(self, self.visit)

    def test_today_is_the_day_of_whoever_looks(self):
        """A new company is on UTC. In Chicago, 7 in the evening is already the next day there."""
        self.env.company.partner_id.tz = False
        with freeze_time("2027-01-05 23:30:00"):  # half past five in the afternoon in Chicago
            tonight = self.arrive(fields.Datetime.to_datetime("2027-01-06 01:00:00"))[1].with_user(self.staff)
            tomorrow = self.arrive(fields.Datetime.to_datetime("2027-01-06 15:00:00"))[1].with_user(self.staff)
            self.assertTrue(tonight.can_mark)
            self.assertFalse(tomorrow.can_mark)
            with self.assertRaises(UserError):
                tomorrow.action_arrived()

    def test_old_ones_are_cleaned_up(self):
        booking = self.arrive()[1]
        self.bookings._gc_old()
        self.assertTrue(booking.exists())
        booking.with_context(from_bridge=True).stop = self.now - timedelta(days=91)
        self.bookings._gc_old()
        self.assertFalse(booking.exists())
