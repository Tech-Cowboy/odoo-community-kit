"""A made-up garden center, Juniper Lane Nursery, to try the door with. Only for a test database.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d staff --http-port 8099' < demo/door.py

If this database is connected to Enterprise, only the people are added: then the events come from there.
"""
from datetime import timedelta

from odoo import fields

assert not env["door.event"].search_count([]), "This database already has events. Use an empty one."
boss = env.ref("base.user_admin")
assert not env["res.users"].search_count([("login", "=like", "%@juniperlane.example"), ("id", "!=", boss.id)]), "The people are here already."
env.company.name = "Juniper Lane Nursery"
boss.write({"name": "Alex Juniper", "email": "alex@juniperlane.example", "tz": "America/Chicago"})


def employee(user, job):
    """Whoever came over from Enterprise already gets the login. Nobody is made a second time."""
    if known := env["hr.employee"].search([("work_email", "=", user.email)], limit=1):
        known.user_id = user
    else:
        env["hr.employee"].create({"name": user.name, "job_title": job, "user_id": user.id, "work_email": user.email})


employee(boss, "Owner")

staff, door, manager = env.ref("base.group_user"), env.ref("bridge_events.group_door"), env.ref("bridge_events.group_door_manager")
people = {}
for name, job, right in (("Dana Whitlock", "Nursery manager", manager), ("Owen Pryce", "Greenhouse lead", door), ("Lena Marsh", "Cashier", door),
                         ("Theo Banks", "Delivery driver", staff), ("Priya Nand", "Plant care", staff)):
    login = name.split()[0].lower() + "@juniperlane.example"
    user = env["res.users"].with_context(no_reset_password=True).create(
        {"name": name, "login": login, "email": login, "tz": "America/Chicago", "group_ids": [(6, 0, (staff | right).ids)]})
    if "odoobot_state" in user:
        user.odoobot_state = "disabled"  # OdooBot greets everybody who is new, in a window right on top of the guests. Not these people.
    people[name.split()[0]] = user
    employee(user, job)

# ------------------------------------------------------------ without Enterprise: events and guests, as if they had come from there
now = fields.Datetime.now().replace(minute=0, second=0)
kinds = ((1, "Adult", 1, 0), (2, "Child", 1, 0), (3, "Family ticket", 4, 0), (4, "Place at the table", 1, 12))
adult, child, family, table = (dict(zip(("id", "name", "seats", "places"), kind)) for kind in kinds)
numbers = iter(range(1, 9999))


def event(number, name, start, hours, place, places=0, tickets=(), slot=0):
    return env["door.event"].create({
        "name": name, "start": start, "stop": start + timedelta(hours=hours), "place": place, "places": places, "tickets": list(tickets),
        "bridge_event": number, "bridge_slot": slot})


def guests(where, text, minutes=None):
    """One line for each guest: name, ticket, and who booked. With minutes, they arrived that long ago and one after the other."""
    kinds = {kind["name"]: kind for kind in where.tickets or []}
    for name, ticket, *booked in (map(str.strip, line.split("|")) for line in text.strip().split("\n")):
        kind, number = kinds.get(ticket, {"id": 0, "seats": 1}), next(numbers)
        values = {
            "name": name, "event_id": where.id, "ticket": ticket, "bridge_ticket": kind["id"], "seats": kind["seats"],
            "booked_by": booked[0] if booked else "", "bridge_guest": number, "code": str(7310000000000000000 + number * 104729)}
        if minutes:
            values |= {
                "inside": kind["seats"], "arrived_at": fields.Datetime.now() - timedelta(minutes=minutes),
                "arrived_by": people[("Owen", "Lena")[number % 2]].id}
            minutes = max(minutes - 2, 1)
        env["door.guest"].create(values)


if not env["ir.config_parameter"].get_str("staff_bridge.key"):
    show = event(1, "Orchid show", now - timedelta(hours=1), 5, "Greenhouse 2", 80, (adult, child, family))
    guests(show, """
        Amara Cole | Adult
        Walter Finch | Adult
        June Finch | Adult | Walter Finch
        The Okafor family | Family ticket
        Peter Lindqvist | Adult
        Sofia Reyes | Adult
        Mateo Reyes | Child | Sofia Reyes
        Harriet Boyle | Adult
        Simone Dubois | Adult
        Grace Tanaka | Adult
        Noor Haddad | Adult
        Elliot Park | Child | Grace Tanaka""", minutes=48)
    guests(show, """
        Rosa Delgado | Adult
        Hugo Delgado | Adult | Rosa Delgado
        Inés Delgado | Child | Rosa Delgado
        The Brennan family | Family ticket
        Marcus Webb | Adult
        Yuki Mori | Adult
        Beatrice Holt | Adult
        Samuel Adeyemi | Adult
        Ruth Adeyemi | Adult | Samuel Adeyemi
        Clara Novak | Adult
        Tomas Novak | Child | Clara Novak
        Ivy Castellano | Adult
        Leonard Moss | Adult
        Fatima Zahra | Adult
        Georgia Pike | Adult
        Dmitri Volkov | Adult
        Anneke de Vries | Adult
        Joel Castellano | Child | Ivy Castellano
        The Ashworth family | Family ticket
        Penelope Chu | Adult""")
    env["door.guest"].search([("name", "=", "Penelope Chu")]).state = "unpaid"
    env["door.guest"].search([("name", "=", "Leonard Moss")]).state = "cancelled"

    workshop = event(2, "Terrarium workshop", now + timedelta(hours=3), 2, "Potting shed", 12, (table,))
    workshop.walk_ins = False
    guests(workshop, "\n".join(f"{name} | Place at the table" for name in (
        "Bram Keller", "Olive Santos", "Naomi Frost", "Curtis Yang", "Delia Marsh-Reed", "Pavel Horak", "Tess Goodwin", "Imani Brooks", "Felix Aubert")))
    for slot, (hours, names) in enumerate((
            (24, "Edith Crane|\nOscar Lund|\nMia Lund|\nRafiq Aziz|"), (26, "Colette Dupuis|\nWarren Oakes|"),
            (28, "Hana Sato|\nBen Whitaker|\nLucy Whitaker|\nAda Bright|\nMiles Grant|")), 1):
        guests(event(3, "Greenhouse tour", now + timedelta(hours=hours), 1, "Main entrance", 15, slot=slot), names)
    guests(event(4, "Bonsai for beginners", now + timedelta(days=5), 3, "Potting shed", 10), "Nils Andersen|\nCarmen Vega|\nTheresa Lowe|")

env.cr.commit()
print("Ready. Open the app Door. Owen and Lena let guests in, Dana also decides who may come without a ticket.")
