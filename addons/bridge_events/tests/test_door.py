from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from .common import DoorCase


@tagged("post_install", "-at_install")
class TestDoor(DoorCase):

    def scan(self, code, event):
        return self.guests.with_user(self.lena).door_scan(code, event.id)

    def test_let_in_and_taken_back(self):
        show = self.there.event()
        number = self.there.guest(show)
        event = self.arrive(show)
        guest = self.ours(number)
        self.assertEqual((event.expected, event.here), (1, 0))
        self.assertEqual(guest.door_let_in()["answer"], "good")
        self.assertEqual((guest.inside, guest.arrived_by, event.here), (1, self.lena, 1))
        again = guest.with_user(self.env.ref("base.user_admin")).door_let_in()
        self.assertEqual((again["answer"], again["guest"]["arrived_by"][1], guest.arrived_by), ("already", "Lena", self.lena))
        guest.door_take_back()
        self.assertEqual((guest.inside, guest.arrived_at, bool(guest.arrived_by), event.here), (0, False, False, 0))

    def test_every_answer_of_the_camera(self):
        show, workshop, tour = self.there.event(), self.there.event("Terrarium workshop", start=3), self.there.event("Tour", start=30)
        for code, there, state in [
                ("GOOD", show, "open"), ("OPEN", show, "draft"), ("GONE", show, "cancel"), ("LATER", workshop, "open"), ("FAR", tour, "open")]:
            self.there.guest(there, code.title(), barcode=code, state=state)
        event, later, _far = [self.arrive(number) for number in (show, workshop, tour)]
        self.assertEqual(self.scan("something else", event), {"answer": "unknown"})
        self.assertEqual(self.scan(" GOOD ", event)["answer"], "good")
        said = self.scan("GOOD", event)
        self.assertEqual((said["answer"], said["guest"]["arrived_by"][1]), ("already", "Lena"))
        self.assertEqual([self.scan(code, event)["answer"] for code in ("OPEN", "GONE")], ["unpaid", "cancelled"])
        self.assertEqual([(said["answer"], said["event"]["name"], said["event"]["open"]) for said in (self.scan("LATER", event), self.scan("FAR", event))],
                         [("other", "Terrarium workshop", True), ("other", "Tour", False)])
        self.assertEqual(sum(self.guests.search([]).mapped("inside")), 1)  # only the good one is in
        self.assertEqual(self.scan("LATER", later)["answer"], "good")

    def test_several_companies(self):
        """The guest list is for the company that has the bridge. Whoever lets people in for another one learns nothing from a ticket of ours."""
        show = self.there.event()
        self.there.guest(show, barcode="GOOD")
        event, other = self.arrive(show), self.env["res.company"].create({"name": "Juniper Lane Shop"})
        shop = new_test_user(self.env, "shop_door", groups="bridge_events.group_door_manager", company_id=other.id, company_ids=[(6, 0, other.ids)])
        self.assertFalse(self.events.with_user(shop).search([]) or self.guests.with_user(shop).search([]))
        self.assertEqual(self.guests.with_user(shop).door_scan("GOOD", event.id), {"answer": "unknown"})
        for way in (event.guest_ids.with_user(shop).door_let_in, lambda: self.guests.with_user(shop).door_add(event.id, "Rosa Delgado")):
            with self.assertRaises(AccessError):
                way()
        self.assertEqual(self.scan("GOOD", event)["answer"], "good")

    def test_a_ticket_for_four(self):
        show = self.there.event()
        family = self.there.guest(show, "Rosa Delgado", barcode="FAMILY", event_ticket_id=self.there.ticket(show, "Family ticket", seats=4))
        event = self.arrive(show)
        guest = self.ours(family)
        self.assertEqual((event.expected, self.scan("FAMILY", event)["answer"]), (4, "how_many"))
        with self.assertRaises(UserError):
            guest.door_let_in(5)
        guest.door_let_in(3)
        self.assertEqual((event.here, self.scan("FAMILY", event)["answer"], event.here), (3, "good", 4))  # one is left, so there is nothing to ask
        self.assertEqual(self.scan("FAMILY", event)["answer"], "already")
        guest.door_take_back(1)
        self.assertEqual((guest.inside, bool(guest.arrived_at)), (3, True))
        guest.door_take_back()
        self.assertEqual((guest.inside, guest.arrived_at), (0, False))

    def test_not_with_this_ticket_and_not_yet(self):
        show, tour = self.there.event(), self.there.event("Tour", start=20)
        unpaid, early = self.there.guest(show, state="draft"), self.there.guest(tour)
        self.arrive(show)
        self.arrive(tour)
        with self.assertRaisesRegex(UserError, "can't be let in"):
            self.ours(unpaid).door_let_in()
        with self.assertRaisesRegex(UserError, "too early"):
            self.ours(early).door_let_in()

    def test_somebody_without_a_ticket(self):
        show = self.there.event(seats_limited=True, seats_max=6)
        adult, family = self.there.ticket(show, places=1), self.there.ticket(show, "Family ticket", seats=4)
        self.there.guest(show, event_ticket_id=family)
        event = self.arrive(show)
        add = self.guests.with_user(self.lena).door_add
        for name, ticket, why in [(" ", adult, "enter a name"), ("Joan", 0, "choose a ticket"), ("Joan", family, "no room")]:
            with self.assertRaisesRegex(UserError, why):
                add(event.id, name, ticket)
        joan = self.guests.browse(add(event.id, " Joan Field ", adult)["id"])
        self.assertEqual((joan.name, joan.ticket, joan.inside, joan.walk_in, joan.arrived_by), ("Joan Field", "Adult", 1, True, self.lena))
        self.assertEqual((event.expected, event.here), (5, 1))
        with self.assertRaisesRegex(UserError, "no room"):  # there is room, but not on this kind of ticket
            add(event.id, "Kim", adult)
        page = self.events.with_user(self.lena).door_load(event.id)["event"]
        self.assertEqual((page["left"], [kind["full"] for kind in page["tickets"]], page["full"]), (1, [True, True], True))
        joan.with_user(self.lena).door_take_back()  # a slip of the finger: nobody by that name is expected any more
        self.assertEqual((joan.state, event.expected, event.here), ("cancelled", 4, 0))
        event.walk_ins = False
        with self.assertRaisesRegex(UserError, "only for guests with a ticket"):
            add(event.id, "Kim", adult)

    def test_two_doors_and_the_last_place(self):
        """Two doors at the same moment would both still see one place. A test can't be two doors, so this looks at how the database keeps them apart:
        whoever gives away a place also touches the event, and then the slower one is stopped, asked again by Odoo, and told that it is full."""
        def touched(event):
            self.env.flush_all()
            self.env.cr.execute("SELECT ctid::text FROM door_event WHERE id = %s", [event.id])
            return self.env.cr.fetchone()
        limited, free = (self.arrive(self.there.event(**values)) for values in ({"seats_limited": True, "seats_max": 6}, {}))
        for event, wanted in ((limited, True), (free, False)):  # without a limit, nobody has to wait for anybody
            before = touched(event)
            self.guests.with_user(self.lena).door_add(event.id, "Joan Field")
            self.assertEqual(touched(event) != before, wanted)

    def test_taking_back_more_than_are_inside(self):
        family = self.there.guest(event := self.there.event(), event_ticket_id=self.there.ticket(event, "Family ticket", seats=4))
        self.arrive(event)
        guest = self.ours(family)
        guest.door_let_in(3)
        guest.door_take_back(1)
        self.assertEqual(guest.inside, 2)
        guest.door_take_back(-9)  # nobody can press this, but Odoo's API takes any number. More than four would then be in.
        self.assertEqual((guest.inside, guest.arrived_at), (0, False))

    def test_who_may_do_what(self):
        show = self.there.event()
        number = self.there.guest(show)
        event = self.arrive(show)
        manager = new_test_user(self.env, "manager_door", groups="base.group_user,bridge_events.group_door_manager")
        event.with_user(manager).walk_ins = True
        for forbidden in (lambda: event.with_user(manager).write({"bridge_event": 7}),  # the bridge reads with its key whatever has this number there
                          lambda: self.events.with_user(self.theo).door_load(), lambda: self.guests.with_user(self.theo).door_scan("x", event.id),
                          lambda: self.ours(number, self.theo).door_let_in(), lambda: self.ours(number, self.theo).door_take_back(),
                          lambda: self.guests.with_user(self.theo).door_add(event.id, "Joan"), lambda: self.ours(number).write({"name": "Joan"}),
                          lambda: self.ours(number).read(["code"]), lambda: event.with_user(self.lena).write({"walk_ins": False})):
            with self.assertRaises(AccessError):
                forbidden()
        self.assertEqual(self.ours(number).door_let_in()["answer"], "good")

    def test_which_event_is_shown(self):
        page = self.events.with_user(self.lena).door_load()
        self.assertEqual((page["events"], page["event"], page["guests"]), ([], False, []))
        late, on, soon, just, over = [self.arrive(self.there.event(name, start)) for name, start in [
            ("Late", 50), ("On", -4), ("Soon", 0.5), ("Just over", -5.5), ("Over", -30)]]
        load = self.events.with_user(self.lena).door_load
        page = load()  # what is on comes first, even if the next one starts in half an hour
        self.assertEqual(([event["name"] for event in page["events"]], page["event"]["name"]), (["Just over", "On", "Soon", "Late"], "On"))
        self.assertEqual((load(late.id)["event"]["name"], load(over.id)["event"]["name"]), ("Late", "On"))
        on.unlink()
        self.assertEqual(load()["event"]["name"], "Soon")
        soon.unlink()
        self.assertEqual((load()["event"]["name"], load()["event"]["open"]), ("Late", False))
        late.unlink()
        self.assertEqual((load()["event"]["name"], load()["event"]["over"]), ("Just over", True))

    def test_over_and_gone(self):
        old, unsent, fresh = [self.there.event(name, start) for name, start in [("Old", -60), ("Unsent", -60), ("Fresh", -30)]]
        number = self.there.guest(unsent)
        events = self.arrive(old) | self.arrive(unsent) | self.arrive(fresh)
        self.assertEqual(len(events), 3)
        self.ours(number).door_let_in()
        events.write({"stop": fields.Datetime.now() - timedelta(days=4)})
        events[2].stop = fields.Datetime.now() - timedelta(days=2)
        self.events._leave()
        self.assertEqual(events.exists().mapped("name"), ["Unsent", "Fresh"])  # what isn't in Enterprise yet, stays
        self.run_queue()
        self.events._leave()
        self.assertEqual(events.exists().mapped("name"), ["Fresh"])
