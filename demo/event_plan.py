"""A made-up garden center, Juniper Lane Nursery, with a season of events: plans, partners, budgets and days by the minute. Only for an empty test database.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/event_plan.py

One of the events, the seed swap, is on while you run this: its timeline lies around the present time, so that the page for the phone has something to say.
"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo.addons.event_plan.clock import due, local, now, today_in, utc

ZONE = ZoneInfo("America/Chicago")
today = today_in(ZONE)

assert not env["event.event"].search_count([("active", "in", (True, False))]), "This database already has events. Use an empty one."
company, boss = env.company, env.ref("base.user_admin")
company.name = "Juniper Lane Nursery"
boss.write({"name": "Alex Juniper", "email": "alex@juniperlane.example", "tz": "America/Chicago", "notification_type": "inbox"})
users = {"Alex": boss}
for name in ("Dana Whitlock", "Owen Pryce", "Lena Marsh", "Theo Banks", "Priya Nand"):
    first, login = name.split()[0], name.split()[0].lower() + "@juniperlane.example"
    groups = env.ref("base.group_user") | env.ref("project.group_project_user")
    if first == "Dana":
        groups |= env.ref("event.group_event_user")  # Dana runs the events; the others see the tasks that are theirs, and nothing of the budget
    users[first] = env["res.users"].with_context(no_reset_password=True).create(
        {"name": name, "login": login, "email": login, "tz": "America/Chicago", "notification_type": "inbox", "group_ids": [(6, 0, groups.ids)]})
if "odoobot_state" in env["res.users"]:
    env["res.users"].search([]).odoobot_state = "disabled"  # no chat with the bot in the message counter

# From here on Dana does it, with her own rights.
env = env(user=users["Dana"], context=dict(env.context, tz="America/Chicago", allowed_company_ids=company.ids))
Plan = env["event.plan"]


def next_weekday(weekday, at_least):
    day = today + timedelta(days=at_least)
    return day + timedelta(days=(weekday - day.weekday()) % 7)


def event(name, day, start, end, **more):
    begin, finish = datetime.combine(day, time(*start)), datetime.combine(day, time(*end))
    if finish < begin:
        finish += timedelta(days=1)
    return env["event.event"].create({
        "name": name, "date_begin": utc(begin, ZONE), "date_end": utc(finish, ZONE), "date_tz": "America/Chicago", "user_id": users["Dana"].id, **more})


def checklist(name):
    return env["event.plan.checklist"].search([("name", "=", name)], limit=1)


def planned(of, name):
    """A plan that was made in time: every task on the day the checklist says, however close the event is today."""
    Plan.make(of.id, "checklist", checklist(name).id)
    days = {line.name: line.offset for line in checklist(name).line_ids}
    for task in of._plan().task_ids:
        task.date_deadline = due(local(of.date_begin, ZONE).date() + timedelta(days=days[task.name]), ZONE)
    return of._plan().task_ids.sorted("date_deadline")


def done_until(tasks, day, *but):
    for task in tasks:
        if local(task.date_deadline, ZONE).date() < day and task.name not in but:
            task.state = "1_done"


def partners(of, *rows):
    for name, role, state, person, phone, brings, back in rows:
        env["event.plan.partner"].create({
            "event_id": of.id, "name": name, "role": role, "state": state, "person": person, "phone": phone, "brings": brings,
            "email": "hello@%s.example" % "".join(letter for letter in name.lower() if letter.isalpha()),
            "follow_up": today + timedelta(days=back) if back is not None else False})


def budget(of, *rows):
    whose = {partner.name: partner.id for partner in of.plan_partner_ids}
    for kind, name, plan, real, paid, partner in rows:
        env["event.plan.cost"].create({
            "event_id": of.id, "kind": kind, "name": name, "planned": plan, "real": real, "paid": paid, "partner_id": whose.get(partner, False)})


def who_and_where(of, *rows):
    """Put real names into the example of the day."""
    for start, who, place in rows:
        moment = of.plan_moment_ids.filtered(lambda moment: moment.name.startswith(start))
        moment.write({"who": who, "place": place or moment.place})


# Who usually does what. A new plan then has a name on almost every task.
usually = {"Grounds": "Theo", "Stock": "Priya", "Publicity": "Priya", "Refreshments": "Lena", "Crew": "Owen"}
for line in env["event.plan.checklist.line"].search([("area_id", "!=", False)]):
    if line.area_id.name in usually:
        line.user_id = users[usually[line.area_id.name]]

# ---- last fall: over, everything done. The next one can be made like this one.
fall = event("Fall open house", next_weekday(5, -84), (10, 0), (16, 0))
for task in planned(fall, "Open house"):
    task.state = "1_done"
Plan.fill_day(fall.id, "checklist", checklist("Open house").id)
partners(fall, ("Bean Wagon Coffee", "supplier", "agreed", "Ruth Calder", "555-0131", "Coffee cart, 9:00 to 3:00", None),
         ("The Porch Band", "stage", "agreed", "Cal Reyes", "555-0118", "Two sets, with their own sound", None),
         ("Thistle Garden Club", "helper", "agreed", "Joan Abbott", "555-0127", "Four people at the potting table", None))
budget(fall, ("cost", "Tent for the front yard", 420, 465, True, ""), ("cost", "Band", 300, 300, True, "The Porch Band"),
       ("cost", "Flyers and road signs", 160, 148.5, True, ""), ("cost", "Soil and pots for the children", 90, 112, True, ""),
       ("income", "Coffee cart, share of sales", 100, 135, True, "Bean Wagon Coffee"))

# ---- in three weeks: a supper for the school garden, well on its way
supper = event("Greenhouse supper", next_weekday(4, 19), (18, 0), (22, 0))
tasks = planned(supper, "Dinner or fundraiser")
# Counted from the supper and not from today: it is 19 to 25 days away, depending on the weekday, and the page should say "8 of 19" on every day.
done_until(tasks, local(supper.date_begin, ZONE).date() - timedelta(days=20), "Second round with the sponsors")
partners(
    supper,
    ("Hollow Oak Catering", "supplier", "agreed", "Marge Ellison", "555-0142", "Three courses for 60 guests", None),
    ("The Porch Band", "stage", "agreed", "Cal Reyes", "555-0118", "Two sets, with their own sound", None),
    ("Bramble Hill Farm", "sponsor", "agreed", "Nora Fitch", "555-0164", "All vegetables, and a table of eight", None),
    ("Fernwood School", "helper", "agreed", "Sam Okafor", "555-0109", "Six students serve dessert", None),
    ("Maple & Pine Bank", "sponsor", "asked", "Helen Voss", "555-0175", "$500 for the school garden", 2),
    ("Tilly's Flower Truck", "supplier", "asked", "Tilly Brandt", "555-0153", "Centerpieces for eight tables", 0),
    ("Corner Press", "supplier", "ask", "Ed Mallory", "555-0188", "Menus and name cards", 4),
    ("Lakeside Rentals", "supplier", "no", "Front office", "555-0190", "Booked out that weekend", None))
budget(supper, ("cost", "Dinner for 60", 1800, 1860, False, "Hollow Oak Catering"), ("cost", "Band", 350, 350, True, "The Porch Band"),
       ("cost", "Rented tables", 240, 0, False, ""), ("cost", "Flowers", 120, 0, False, "Tilly's Flower Truck"),
       ("cost", "Permit for the evening", 45, 45, True, ""), ("cost", "Invitations", 60, 54, True, ""),
       ("income", "60 tickets at $45", 2700, 0, False, ""), ("income", "Table of eight", 400, 400, True, "Bramble Hill Farm"),
       ("income", "Gift for the school garden", 500, 0, False, "Maple & Pine Bank"))
Plan.fill_day(supper.id, "checklist", checklist("Dinner or fundraiser").id)
who_and_where(
    supper, ("The room", "Owen, Theo", "Greenhouse 1"), ("Kitchen arrives", "Hollow Oak Catering", "Side gate"),
    ("One song", "The Porch Band", "Greenhouse 1"),
    ("First round", "Lena, Priya", "Herb garden"), ("Everybody sits", "Dana", "Greenhouse 1"), ("Dinner", "Hollow Oak Catering", ""), ("The five", "Alex", ""),
    ("Dessert", "Fernwood School, Lena", ""), ("Prizes", "Dana, Priya", ""), ("Goodbye", "Dana, Alex", ""), ("Clear", "Owen, Theo", ""))
Plan.new_link(supper.id)

# ---- soon: a workshop and a stand at the market
workshop = event("Succulent workshop", next_weekday(5, 8), (10, 0), (12, 0))
# It is 8 to 14 days away. Counted from its own day, like the supper, so that it looks the same on every weekday.
done_until(planned(workshop, "Workshop"), local(workshop.date_begin, ZONE).date() - timedelta(days=8), "Order material for every seat, plus two")
Plan.fill_day(workshop.id, "checklist", checklist("Workshop").id)
budget(workshop, ("cost", "Plants, pots and gravel", 130, 124.8, True, ""), ("income", "12 seats at $35", 420, 385, False, ""))
market = event("Riverside farmers market", next_weekday(6, 14), (7, 0), (13, 0))
done_until(planned(market, "Market stand"), today)
budget(market, ("cost", "Space at the market", 60, 60, True, ""), ("cost", "Gas", 25, 0, False, ""))

# ---- later: a birthday nobody has planned yet, and the big day of spring. Both start without a plan.
event("Harlan birthday party", next_weekday(5, 33), (17, 0), (22, 0))
event("Spring open house", next_weekday(5, 63), (10, 0), (16, 0))

# ---- called off, with tasks still on the list
walk = event("Winter garden walk", next_weekday(6, 10), (13, 0), (15, 0))
Plan.make(walk.id)
for name, days in (("Print the route", -5), ("Put salt on the path", 0), ("Hot cider at the end", 0)):
    Plan.save_task(walk.id, False, {"name": name, "days": days, "user": users["Theo"].id})
walk.kanban_state = "cancel"

# ---- today, right now
start = now() - timedelta(minutes=95 + now().minute % 5, seconds=now().second)
swap = env["event.event"].create({
    "name": "Seed swap", "date_begin": start, "date_end": start + timedelta(hours=4), "date_tz": "America/Chicago",
    "user_id": users["Dana"].id})
Plan.make(swap.id)
for name, days, who, done in (
        ("Ask the garden club for their seed boxes", -21, "Priya", True), ("Post the date on the door", -14, "Lena", True),
        ("Envelopes, pens and labels", -7, "Priya", True),
        ("Carry the benches into greenhouse 2", 0, "Theo", True), ("Count who came", 1, "Lena", False), ("Thank the garden club", 1, "Dana", False)):
    Plan.save_task(swap.id, False, {"name": name, "days": days, "user": users[who].id})
    if done:
        Plan.tick(swap._plan().task_ids.filtered(lambda task: task.name == name).id, True)
for after, lasts, name, who, place, note, team in (
        (-60, 0, "Tables and signs out", "Theo, Owen", "Greenhouse 2", "", True),
        (0, 0, "Doors open", "Lena", "Main gate", "", False),
        (15, 60, "Seed tables, everybody swaps", "Everybody", "Greenhouse 2", "Take ten, leave ten", False),
        (70, 60, "Plant doctor", "Lena", "Front yard", "", False),  # goes on next to the talk: two things at the same time
        (80, 30, "Talk: Tomatoes that stand a hot summer", "Owen", "Greenhouse 1", "Bring your questions", False),
        (110, 30, "Potting table for children", "Priya, Thistle Garden Club", "Greenhouse 2", "Free, one pot each", False),
        (140, 15, "Coffee and pie", "Bean Wagon Coffee", "Front yard", "", False),
        (155, 0, "Break for the crew, in two turns", "Everybody", "Potting shed", "Lena starts", True),
        (170, 45, "Tour behind the scenes", "Dana, Owen", "Meet at the main gate", "", False),
        (215, 25, "Raffle: three rose bushes", "Dana", "Front yard", "", False),
        (240, 45, "Clear up", "Theo, Owen, Lena", "Greenhouse 2", "", True)):
    env["event.plan.moment"].create({
        "event_id": swap.id, "start": start + timedelta(minutes=after), "minutes": lasts,
        "name": name, "who": who, "place": place, "note": note, "team_only": team})
Plan.new_link(swap.id)

env["mail.notification"].sudo().search([]).is_read = True  # everybody starts with an empty inbox
for member in env["discuss.channel.member"].sudo().search([]):  # and has read Odoo's own hello in the channel "general"
    member.new_message_separator = max(member.channel_id.message_ids.ids, default=0) + 1
env.cr.commit()
print("Ready. Dana Whitlock runs the events: dana@juniperlane.example. Give the users passwords under Settings > Users.")
print("The page for the phone, on right now: the address of your Odoo, and then /event-day/" + env["event.plan.link"].search([("event_id", "=", swap.id)]).key)
