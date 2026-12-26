from datetime import timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo import fields
from odoo.tests import tagged

from .common import DoorCase


@tagged("post_install", "-at_install")
class TestBridge(DoorCase):

    # ---- from Enterprise
    def test_an_event_comes_with_its_guests(self):
        rosa = self.there.add("res.partner", name="Rosa Delgado")
        show = self.there.event(address_id=self.there.add("res.partner", name="Greenhouse 2"), seats_limited=True, seats_max=80)
        adult = self.there.ticket(show, places=50)
        first = self.there.guest(show, "Hugo Delgado", partner_id=rosa, event_ticket_id=adult)
        self.there.guest(show, "Rosa Delgado", partner_id=rosa, event_ticket_id=adult)
        self.there.guest(show, "", partner_id=rosa)
        self.there.guest(show, "Penelope Chu", state="draft")
        self.there.guest(show, "Leonard Moss", state="cancel")
        event = self.arrive(show)
        self.assertEqual((event.name, event.place, event.places, event.expected), ("Orchid show", "Greenhouse 2", 80, 3))
        self.assertEqual(event.tickets, [{"id": adult, "name": "Adult", "places": 50, "seats": 1}])
        self.assertEqual(sorted(event.guest_ids.mapped(lambda guest: (guest.name, guest.booked_by or "", guest.state))), [
            ("Hugo Delgado", "Rosa Delgado", "good"), ("Leonard Moss", "", "cancelled"), ("Penelope Chu", "", "unpaid"),
            ("Rosa Delgado", "", "good"), ("Rosa Delgado", "", "good")])
        self.assertEqual(self.jobs.search_count([]), 1)  # however many guests, it is one job
        asked = {name for _model, method, values in self.there.asked if method == "search_read" for name in values["fields"]}
        self.assertFalse(asked & {"email", "phone"})

        self.theirs(first).update(name="Hugo A. Delgado", state="cancel")
        self.hook("event.registration", first)
        self.assertEqual((self.ours(first).name, self.ours(first).state, event.expected), ("Hugo A. Delgado", "cancelled", 2))

    def test_an_order_is_confirmed(self):
        show = self.there.event()
        number = self.there.guest(show, barcode="LATE", state="draft")
        event = self.arrive(show)
        self.assertEqual(self.guests.door_scan("LATE", event.id)["answer"], "unpaid")
        self.theirs(number)["state"] = "open"
        self.hook("event.registration", number)
        self.assertEqual(self.guests.door_scan("LATE", event.id)["answer"], "good")

    def test_events_that_are_not_for_the_door(self):
        show, far, long_ago = self.there.event(), self.there.event(start=24 * 70), self.there.event(start=-24 * 10)
        guest = self.there.guest(show)
        self.assertEqual([len(self.arrive(number)) for number in (show, far, long_ago)], [1, 0, 0])
        self.ours(guest).door_let_in()
        self.theirs(show, "event.event")["kanban_state"] = "cancel"
        self.events._bridge_in(show)
        self.assertTrue(self.ours(guest).exists())  # stays until Enterprise knows who had arrived already
        self.assertFalse(self.arrive(show))
        self.assertEqual(self.theirs(guest)["state"], "done")

    def test_time_slots(self):
        tour = self.there.event("Greenhouse tour", start=-200, hours=24 * 40, is_multi_slots=True)
        morning, noon, over = self.there.slot(tour, 1), self.there.slot(tour, 4), self.there.slot(tour, -150)
        number = self.there.guest(tour, event_slot_id=morning, barcode="TOUR")
        self.there.guest(tour, "Was there last week", event_slot_id=over)
        events = self.arrive(tour)
        self.assertEqual([(event.bridge_slot, event.expected) for event in events], [(morning, 1), (noon, 0)])
        self.assertEqual(self.guests.door_scan("TOUR", events[1].id)["answer"], "other")
        self.theirs(number)["event_slot_id"] = noon  # comes at another time
        self.hook("event.registration", number)
        self.assertEqual((self.ours(number).event_id, events.mapped("expected")), (events[1], [0, 1]))
        del self.there.rows["event.slot"][morning]
        self.assertEqual(self.arrive(tour).bridge_slot, noon)
        self.assertEqual(self.events._bridge_compare(), 0)

    def test_arrived_over_there(self):
        show = self.there.event()
        number = self.there.guest(show)
        self.arrive(show)
        self.theirs(number).update(state="done", date_closed="2026-05-05 12:00:00")
        self.hook("event.registration", number)
        guest = self.ours(number)
        self.assertEqual((guest.inside, str(guest.arrived_at), bool(guest.arrived_by)), (1, "2026-05-05 12:00:00", False))
        self.assertEqual(guest.door_let_in()["answer"], "already")
        self.theirs(number).update(state="open", date_closed=False)
        self.hook("event.registration", number)
        self.assertEqual((guest.inside, guest.arrived_at), (0, False))

    def test_deleted_over_there(self):
        show = self.there.event()
        gone, inside, *many = [self.there.guest(show, f"Guest {number}") for number in range(24)]
        event = self.arrive(show)
        self.ours(inside).door_let_in()
        self.run_queue()
        del self.there.rows["event.registration"][gone]
        self.hook("event.registration", gone)
        self.assertEqual(len(event.guest_ids), 23)
        del self.there.rows["event.registration"][inside]
        self.assertEqual(self.events._bridge_compare(), 0)
        self.assertTrue(self.ours(inside).exists())  # who is here, is here, whatever happened to the ticket
        for number in many:
            del self.there.rows["event.registration"][number]
        self.events._bridge_compare()
        self.events._bridge_compare()
        self.assertEqual(len(event.guest_ids), 23)
        self.assertEqual(self.jobs.search_count([("state", "=", "failed")]), 1)  # says once that something looks wrong

    def test_an_event_deleted_over_there(self):
        show = self.there.event()
        came, away = self.there.guest(show), self.there.guest(show, "Beatrice Holt")
        event = self.arrive(show)
        self.ours(came).door_let_in()
        self.run_queue()
        self.there.rows["event.registration"].clear()
        del self.there.rows["event.event"][show]
        self.assertEqual(self.events._bridge_compare(), 1)
        self.run_queue()
        self.assertEqual((event.guest_ids, event.here), (self.ours(came) + self.ours(away), 1))  # the people are in the room
        self.assertTrue(self.jobs.search_count([("number", "=", show), ("result", "like", "kept here")]))
        self.assertEqual(self.events._bridge_compare(), 0)  # it was said once, and every hour would be too often
        self.ours(came).door_take_back()
        self.run_queue()
        self.assertEqual(self.events._bridge_compare(), 1)
        self.run_queue()
        self.assertFalse(event.exists())

    # ---- to Enterprise
    def test_arrived_goes_there(self):
        show = self.there.event()
        number = self.there.guest(show)
        self.arrive(show)
        guest = self.ours(number)
        guest.door_let_in()
        self.assertTrue(guest.bridge_changed)
        self.run_queue()
        self.assertEqual((self.theirs(number)["state"], self.theirs(number)["date_closed"]), ("done", str(guest.arrived_at)))
        self.assertFalse(guest.bridge_changed)
        self.hook("event.registration", number)  # our own change comes back as a webhook, and changes nothing
        self.assertEqual((guest.inside, guest.arrived_by, self.jobs.search_count([("direction", "=", "out")])), (1, self.lena, 1))
        guest.door_take_back()
        self.run_queue()
        self.assertEqual((self.theirs(number)["state"], self.theirs(number)["date_closed"]), ("open", False))
        self.assertFalse(self.jobs.search([("result", "like", guest.name)]))  # the list of jobs is kept, so nobody's name is in it

    def test_a_ticket_for_four_goes_there(self):
        show = self.there.event()
        family = self.there.guest(show, event_ticket_id=self.there.ticket(show, "Family ticket", seats=4))
        self.arrive(show)
        guest = self.ours(family)
        for step, state, left in [(3, "open", 1), (1, "done", 0), (-1, "open", 1), (-2, "open", 3)]:
            guest.door_let_in(step) if step > 0 else guest.door_take_back(-step)
            self.run_queue()
            self.assertEqual((self.theirs(family)["state"], self.there.left(self.theirs(family))), (state, left))
        self.there.action_attend_event(self.theirs(family))  # and one comes in over there
        self.hook("event.registration", self.there.last)
        self.assertEqual((guest.inside, len(guest.event_id.guest_ids)), (2, 1))

    def test_both_sides_change(self):
        show = self.there.event()
        number = self.there.guest(show)
        self.arrive(show)
        guest = self.ours(number)
        guest.door_let_in()
        self.theirs(number).update(name="Anneke Jansen", state="cancel")
        self.jobs._add_work("in", "guest", number)
        self.run_queue()  # she is inside, so that is what counts. The new name comes over as well.
        self.assertEqual((self.theirs(number)["state"], guest.name, guest.inside), ("done", "Anneke Jansen", 1))

    def test_somebody_without_a_ticket_goes_there_once(self):
        show = self.there.event()
        event = self.arrive(show)
        guest = self.guests.browse(self.guests.with_user(self.lena).door_add(event.id, "Joan Field")["id"])
        number = guest._enter()  # an earlier try got through, but its answer didn't
        self.hook("event.registration", number)  # and here is the webhook for it, so two jobs are about her
        self.assertEqual((guest.bridge_guest, len(event.guest_ids), len(self.there.rows["event.registration"])), (number, 1, 1))
        row = self.theirs(number)
        self.assertEqual((row["name"], row["state"], row["date_closed"], row["barcode"]), ("Joan Field", "done", str(guest.arrived_at), guest.code))
        sent = next(values["vals_list"][0] for _model, method, values in self.there.asked if method == "create")
        self.assertFalse(sent.keys() & {"email", "partner_id"})  # so there is nobody Enterprise could write to
        guest.door_take_back()
        self.run_queue()
        self.assertEqual((row["state"], guest.state), ("cancel", "cancelled"))
        slip = self.guests.browse(self.guests.with_user(self.lena).door_add(event.id, "Joan Feild")["id"])
        slip.door_take_back()  # so quickly that Enterprise never hears of her
        self.run_queue()
        self.assertEqual((len(self.there.rows["event.registration"]), slip.bridge_changed), (1, False))

    # ---- when something is in the way
    def test_the_line_is_down(self):
        show = self.there.event()
        first, second = self.there.guest(show), self.there.guest(show, "Beatrice Holt")
        event = self.arrive(show)
        self.there.down = True
        self.assertEqual(self.ours(first).door_let_in()["answer"], "good")
        self.guests.with_user(self.lena).door_add(event.id, "Joan Field")
        self.run_queue("waiting")
        page = self.events.with_user(self.lena).door_load()
        self.assertEqual((page["unsent"], page["late"]), (2, False))
        with freeze_time(fields.Datetime.now() + timedelta(minutes=1)):  # then the page says so
            self.assertTrue(self.events.with_user(self.lena).door_load()["late"])
        self.theirs(second)["state"] = "done"  # and nobody told us
        self.there.down = False
        self.events._bridge_compare()
        self.run_queue()
        self.assertEqual([row["state"] for row in self.there.rows["event.registration"].values()], ["done", "done", "done"])
        self.assertEqual((event.here, self.events.with_user(self.lena).door_load()["unsent"]), (3, 0))
        self.assertEqual(self.events._bridge_compare(), 0)

    def test_the_comparison_finds_what_no_webhook_told(self):
        show, news = self.there.event(), self.there.event("Bonsai for beginners", start=100)
        number = self.there.guest(show)
        event = self.arrive(show)
        self.theirs(number)["name"] = "Anneke Jansen"
        self.there.guest(show, "Beatrice Holt")
        self.theirs(show, "event.event")["date_end"] = str(event.stop + timedelta(hours=1))
        self.assertEqual(self.events._bridge_compare(), 2)
        self.events._bridge_compare()  # runs every hour, but one waiting job is enough
        self.assertEqual(self.jobs.search_count([("state", "=", "waiting")]), 2)
        self.run_queue()
        self.assertEqual((event.expected, self.ours(number).name), (2, "Anneke Jansen"))
        self.assertTrue(self.events.search([("bridge_event", "=", news)]))
        self.assertEqual(self.events._bridge_compare(), 0)
        del self.there.rows["event.event"][news]
        self.events._bridge_compare()
        self.run_queue()
        self.assertFalse(self.events.search([("bridge_event", "=", news)]))

    def test_every_job_is_saved_when_it_is_done(self):
        show = self.there.event()
        numbers = [self.there.guest(show, f"Guest {number}") for number in range(3)]
        self.arrive(show)
        for number in numbers:
            self.ours(number).door_let_in()
        saved = []
        with patch.object(self.registry["ir.cron"], "_commit_progress", lambda _self, done=0, remaining=None: saved.append((done, remaining))):
            self.jobs._run_queue()
        self.assertEqual(saved, [(1, None)] * 3 + [(0, 0)])
        self.assertEqual({self.theirs(number)["state"] for number in numbers}, {"done"})
        self.assertEqual(self.jobs.search_count([("state", "=", "waiting"), ("next_try", "<=", fields.Datetime.now())]), 0)
