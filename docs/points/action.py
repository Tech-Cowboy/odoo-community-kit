# Staff points, text 2 of 2. By Kavalo, www.kavalo.ai, LGPL-3.
# The one thing the bridge user may do with points: look, and book a place. Prices, balances and free places are read here, never taken from the caller.
asked = env.context.get("staff_points")
asked = asked if isinstance(asked, dict) else {}
env = env(su=True, context={})  # the caller has no rights on these tables, and nothing else that it sent along counts
people, offers, attendees = env["x_points_person"], env["x_points_offer"], env["event.registration"]

def number(name):
    value = asked.get(name)
    return int(value) if isinstance(value, int) else 0

def open_offers():
    """Workshops that can still be booked. Events with ticket types or time slots need a choice that we don't offer."""
    coming = offers.search([("x_price", ">", 0), ("x_event_id.active", "=", True), ("x_event_id.date_begin", ">", datetime.datetime.now()), ("x_event_id.stage_id.pipe_end", "=", False)], order="id")
    return coming.filtered(lambda offer: offer.x_event_id.kanban_state != "cancel" and not offer.x_event_id.is_multi_slots and not offer.x_event_id.event_ticket_ids)

def left(event):
    return event.seats_available if event.seats_limited and event.seats_max else None  # None: no limit

def places(event):
    return attendees.search([("event_id", "=", event.id), ("state", "!=", "cancel")])

def book():
    """Two things have to be free of doubt here: the points, and the place. The two writes in the middle see to that."""
    person = people.search([("x_contact_id", "=", number("contact"))], order="id", limit=1)
    offer = open_offers() & offers.browse(number("workshop"))
    if not person:
        return {"ok": False, "code": "unknown"}
    if not offer:
        return {"ok": False, "code": "closed"}
    event, partner, price = offer.x_event_id, person.x_contact_id, offer.x_price
    if partner in places(event).partner_id:
        return {"ok": True, "code": "booked"}  # pressed twice, or the first answer got lost
    if left(event) is not None and left(event) < 1:
        return {"ok": False, "code": "full"}
    if sum(person.x_line_ids.mapped("x_points")) < price:
        return {"ok": False, "code": "points"}
    # Everybody who books this workshop writes the first row, and everybody who gives or uses this person's points writes the second.
    # If two do it at once, the database lets one through. Odoo starts the other one again from the top, where it sees what is left.
    offer.write({"x_booked": offer.x_booked + 1})
    env.flush_all()
    person.write({"x_line_ids": [(0, 0, {"x_name": event.name, "x_points": -price})]})
    env.flush_all()
    attendees.create({"event_id": event.id, "partner_id": partner.id, "name": partner.name, "email": partner.email, "state": "open"})
    return {"ok": True, "code": "booked"}

def look():
    """What the staff side shows. Of the attendees, only those who are in the points table."""
    staff, workshops = people.search([], order="id"), []
    for offer in open_offers():
        event = offer.x_event_id
        workshops.append({
            "number": offer.id, "name": event.name, "start": str(event.date_begin), "stop": str(event.date_end), "place": event.address_id.name or "",
            "price": offer.x_price, "left": left(event), "booked": (places(event).partner_id & staff.x_contact_id).ids})
    return {"people": [{"contact": one.x_contact_id.id, "points": one.x_points} for one in staff], "workshops": workshops}

answer = book() if asked.get("do") == "book" else {"ok": True, "code": "look"}
action = {**answer, **look()}
