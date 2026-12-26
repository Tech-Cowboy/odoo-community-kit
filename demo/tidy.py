"""A made-up garden center, Juniper Lane Nursery, to see boards, lists and forms with something in them. Only for an empty test database.
It fills whatever is installed: CRM, Project, Calendar, Employees, Time Off, Recruitment, Maintenance.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/tidy.py
"""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("America/Chicago")
today = datetime.now(ZONE).date()


def day(number):
    """That many working days from today; 0 is today, -2 the day before yesterday or so."""
    found, step = today, 1 if number > 0 else -1
    while number:
        found += timedelta(days=step)
        number -= step if found.weekday() < 5 else 0
    return found


def at(number, hour, minute=0):
    """The same with a time, as it is stored: in UTC."""
    return datetime.combine(day(number), time(hour, minute), ZONE).astimezone(timezone.utc).replace(tzinfo=None)


has = lambda model: model in env
for model in filter(has, ("crm.lead", "project.project", "maintenance.request", "hr.applicant", "hr.leave")):
    assert not env[model].with_context(active_test=False).search_count([]), "This database is in use already. Take an empty one."
assert not env["res.users"].search_count([("login", "=", "dana@juniperlane.example")]), "The made-up company is in this database already."
# Everything below stays quiet: nobody gets an email or a notification about it.
env = env(context={**env.context, "mail_activity_quick_update": True, "mail_auto_subscribe_no_notify": True, "no_mail_to_attendees": True})
company, boss = env.company, env.ref("base.user_admin")
company.write({"name": "Juniper Lane Nursery", "email": "hello@juniperlane.example", "phone": "(312) 555-0100"})
boss.write({"name": "Alex Juniper", "tz": "America/Chicago", "email": "alex@juniperlane.example"})

# ---------------------------------------------------------------------------------------------------- the people who work here
rights = ["base.group_user", "sales_team.group_sale_salesman_all_leads", "project.group_project_manager", "maintenance.group_equipment_manager"]
rights = [group.id for name in rights if (group := env.ref(name, raise_if_not_found=False))]
users, staff = {"Alex": boss}, {}
departments = {name: env["hr.department"].create({"name": name}) for name in ("Greenhouse", "Shop", "Deliveries")} if has("hr.department") else {}
for number, (name, job, where) in enumerate((
        ("Alex Juniper", "Owner", "Shop"), ("Dana Whitlock", "Nursery manager", "Greenhouse"), ("Owen Pryce", "Greenhouse lead", "Greenhouse"),
        ("Lena Marsh", "Cashier", "Shop"), ("Theo Banks", "Delivery driver", "Deliveries"), ("Priya Nand", "Plant care", "Greenhouse"))):
    first = name.split()[0]
    login = f"{first.lower()}@juniperlane.example"
    if first != "Alex":
        users[first] = env["res.users"].with_context(no_reset_password=True).create(
            {"name": name, "login": login, "email": login, "phone": f"(312) 555-010{number}", "tz": "America/Chicago", "group_ids": [(6, 0, rights)]})
    if has("hr.employee"):
        me = env["hr.employee"].search([("user_id", "=", users[first].id)], limit=1) or env["hr.employee"].create({"name": name, "user_id": users[first].id})
        me.write({"name": name, "job_title": job, "department_id": departments[where].id, "work_email": login, "work_phone": f"(312) 555-010{number}"})
        staff[first] = me
if staff:
    for first in ("Owen", "Lena", "Theo", "Priya"):
        staff[first].parent_id = staff["Dana"]
    staff["Dana"].parent_id = staff["Alex"]

if "odoobot_state" in env["res.users"]._fields:
    env["res.users"].search([]).odoobot_state = "disabled"  # or Odoo's robot opens a chat window on top of everybody's first screen

# ---------------------------------------------------------------------------------------------------- the people who buy here
Partner, customers = env["res.partner"], {}
for number, (name, city, person, job) in enumerate((
        ("Maple Street School", "Alder Creek", "Ruth Calloway", "Principal"), ("Harbor Street Café", "Fairhaven", "Marco Bell", "Owner"),
        ("Cedar Dental", "Alder Creek", "Dr. Amy Finch", "Dentist"), ("Riverside Inn", "Fairhaven", "Joel Hart", "Manager"),
        ("Oak Row Homeowners", "Alder Creek", "Bess Conway", "Chair"), ("Willow Weddings", "Fairhaven", "Ines Moreau", "Planner"),
        ("Linden Court Apartments", "Alder Creek", "Tom Akers", "Caretaker"), ("Fig & Thyme Bistro", "Fairhaven", "Lucia Romero", "Chef"),
        ("Birch Hill Farm", "Stonebridge", "Hank Doyle", "Farmer"), ("Town of Alder Creek", "Alder Creek", "Paula Yates", "Parks office"),
        ("Pine Street Library", "Alder Creek", "Simon Reed", "Librarian"), ("Meadow View Care Home", "Stonebridge", "Grace Obi", "Director"),
        ("Little Acorns Preschool", "Alder Creek", "Kim Sato", "Head teacher"), ("Brightwood Builders", "Stonebridge", "Carl Jensen", "Site manager")), 10):
    site = "".join(letter for letter in name.lower().replace("é", "e") if letter.isalpha()) + ".example"
    customers[name] = Partner.create({
        "name": name, "is_company": True, "city": city, "street": f"{number * 7} {name.split()[0]} Street", "zip": "60000",
        "email": f"office@{site}", "phone": f"(312) 555-01{number}", "website": f"https://www.{site}"})
    Partner.create({"name": person, "parent_id": customers[name].id, "function": job, "email": f"{person.split()[-1].lower()}@{site}", "phone": f"(312) 555-01{number + 30}"})


def plan(record, kind, number, summary, who="Alex"):
    """Something to do next: late, today or planned, as the bar of colors on a board counts it."""
    record.activity_schedule(f"mail.mail_activity_data_{kind}", day(number), summary, user_id=users[who].id)


if has("crm.lead"):
    stage = {name: env.ref(f"crm.stage_lead{number}") for number, name in enumerate(("new", "sure", "offer", "won"), 1)}
    tags = {name: env["crm.tag"].create({"name": name, "color": color}).id for name, color in (("Landscaping", 10), ("Weddings", 5), ("Offices", 4), ("Schools", 3))}
    for name, customer, where, worth, stars, who, tag, todo in (
            ("Hedges for the school yard", "Maple Street School", "new", 6400, 2, "Alex", "Schools", ("call", 0, "Ask when we may measure")),
            ("Planters for the terrace", "Harbor Street Café", "new", 1850, 1, "Lena", "", None),
            ("Plants for the front desk", "Cedar Dental", "new", 2900, 0, "Lena", "Offices", ("email", 2, "Send photos")),
            ("Shade trees for the parking lot", "Riverside Inn", "new", 9800, 2, "Dana", "Landscaping", ("call", -3, "Call back about the date")),
            ("Raised beds for the garden club", "Oak Row Homeowners", "new", 3200, 0, "", "Landscaping", ("todo", 4, "Count the beds")),
            ("Wedding in June", "Willow Weddings", "new", 4750, 3, "Lena", "Weddings", ("call", 0, "Which flowers?")),
            ("Plants for the new lobby", "Linden Court Apartments", "new", 5600, 0, "", "Offices", None),
            ("Herb garden behind the kitchen", "Fig & Thyme Bistro", "new", 1400, 1, "Priya", "", ("email", -1, "Send the list of herbs")),
            ("Roof garden, second building", "Linden Court Apartments", "sure", 14500, 3, "Dana", "Landscaping", ("meeting", 3, "Look at the roof")),
            ("Fruit trees for the orchard walk", "Birch Hill Farm", "sure", 7300, 1, "Owen", "Landscaping", ("call", -2, "Which kinds?")),
            ("Flower baskets for Main Street", "Town of Alder Creek", "sure", 11200, 2, "Alex", "", ("todo", 0, "Count the lamp posts")),
            ("Care plan for forty plants", "Pine Street Library", "sure", 3600, 0, "Priya", "Offices", ("call", 1, "When are they closed?")),
            ("Garden for the courtyard", "Meadow View Care Home", "sure", 8900, 2, "Alex", "Landscaping", None),
            ("Table flowers for the spring menu", "Fig & Thyme Bistro", "sure", 1150, 0, "Lena", "", ("email", 8, "Send prices")),
            ("Hedge along the playground", "Little Acorns Preschool", "offer", 4300, 2, "Alex", "Schools", ("call", -5, "Did they get the offer?")),
            ("Gardens for six new homes", "Brightwood Builders", "offer", 28500, 3, "Alex", "Landscaping", ("meeting", 0, "Walk over the site")),
            ("Green wall in the waiting room", "Cedar Dental", "offer", 6200, 1, "Priya", "Offices", ("email", 2, "Send the drawing")),
            ("Planting day with the fourth grade", "Maple Street School", "offer", 1950, 0, "Owen", "Schools", ("todo", 5, "Order small pots")),
            ("Window boxes for the inn", "Riverside Inn", "won", 2700, 1, "Lena", "", None),
            ("Cherry trees for the entrance", "Pine Street Library", "won", 3400, 0, "Owen", "Landscaping", ("todo", 3, "Deliver the trees")),
            ("Flowers for the opening party", "Harbor Street Café", "won", 890, 0, "Lena", "", None)):
        lead = env["crm.lead"].create({
            "name": name, "type": "opportunity", "partner_id": customers[customer].id, "stage_id": stage[where].id, "expected_revenue": worth,
            "priority": str(stars), "user_id": users[who].id if who else False, "tag_ids": [(6, 0, [tags[tag]] if tag else [])],
            "date_deadline": day(6 + worth % 23)})
        if todo:
            plan(lead, *todo, who or "Alex")

if has("project.project"):
    stages = env["project.task.type"].create([
        {"name": "To do", "sequence": 1}, {"name": "Working on it", "sequence": 2}, {"name": "Waiting", "sequence": 3}, {"name": "Done", "sequence": 4, "fold": True}])
    state = {"check": "02_changes_requested", "good": "03_approved", "done": "1_done"}
    labels = {name: env["project.tags"].create({"name": name, "color": color}).id for name, color in (("Outside", 10), ("Print", 4), ("Order", 2))}
    projects = {name: env["project.project"].create({
        "name": name, "user_id": users[who].id, "privacy_visibility": "employees", "type_ids": [(6, 0, stages.ids)], "color": color, "date_start": day(-8), "date": day(end)})
        for name, who, color, end in (("Spring opening", "Dana", 10, 30), ("New greenhouse", "Owen", 4, 55), ("Online shop", "Lena", 3, 40), ("Autumn catalog", "Priya", 2, 80))}
    for name, where, who, step, until, label, how, star in (
            ("Plan the opening day", "Spring opening", ["Dana"], 1, 0, "", "", 1), ("Print the price tags", "Spring opening", ["Lena"], 0, 1, "Print", "", 0),
            ("Sow the first herbs", "Spring opening", ["Priya"], 1, -1, "", "good", 0), ("Repaint the sign", "Spring opening", ["Theo"], 0, 2, "Outside", "", 0),
            ("Invite the neighbors", "Spring opening", [], 0, 4, "Print", "", 0), ("Pot the tomatoes", "Spring opening", ["Priya"], 0, 1, "", "", 0),
            ("Rent folding tables", "Spring opening", [], 0, 3, "Order", "", 0), ("Choose the music", "Spring opening", [], 0, False, "", "", 0),
            ("Set up the coffee cart", "Spring opening", ["Lena"], 0, 5, "Outside", "", 0), ("Write the flyer", "Spring opening", ["Dana"], 2, 0, "Print", "check", 1),
            ("Mark the parking spots", "Spring opening", ["Theo", "Owen"], 0, 6, "Outside", "", 0), ("Order the seeds", "Spring opening", ["Priya"], 3, -6, "Order", "done", 0),
            ("Clean the tables outside", "Spring opening", ["Theo"], 3, -3, "Outside", "done", 0), ("Pick a date", "Spring opening", ["Dana"], 3, -9, "", "done", 0),
            ("Pour the foundation", "New greenhouse", ["Owen", "Theo"], 1, 2, "Outside", "", 1), ("Order the glass", "New greenhouse", ["Owen"], 2, -2, "Order", "check", 1),
            ("Set up the watering", "New greenhouse", ["Owen"], 0, 9, "", "", 0), ("Pick up the frame", "New greenhouse", ["Theo"], 0, 7, "Outside", "", 0),
            ("Get the building permit", "New greenhouse", ["Alex"], 3, -7, "", "done", 0), ("Photograph the plants", "Online shop", ["Lena"], 1, 1, "", "", 0),
            ("Write plant care notes", "Online shop", ["Priya"], 1, 3, "", "good", 0), ("Choose a delivery partner", "Online shop", [], 0, 4, "", "", 0),
            ("Test the checkout", "Online shop", ["Lena"], 0, 12, "", "", 0), ("Collect ideas", "Autumn catalog", ["Priya"], 0, 20, "", "", 0)):
        env["project.task"].create({
            "name": name, "project_id": projects[where].id, "user_ids": [(6, 0, [users[one].id for one in who])], "stage_id": stages[step].id,
            "date_deadline": until is not False and at(until, 17), "tag_ids": [(6, 0, [labels[label]] if label else [])],
            "state": state.get(how, "01_in_progress"), "priority": str(star)})

if has("maintenance.request"):
    kinds = {name: env["maintenance.equipment.category"].create({"name": name}).id for name in ("Vehicles", "Greenhouse", "Shop")}
    things = {name: env["maintenance.equipment"].create({"name": name, "category_id": kinds[kind], "serial_no": f"JL-{number}", "owner_user_id": boss.id}).id for number, (name, kind) in enumerate((
        ("Delivery van", "Vehicles"), ("Forklift", "Vehicles"), ("Greenhouse heater", "Greenhouse"), ("Water pump", "Greenhouse"), ("Potting machine", "Greenhouse"), ("Cash register", "Shop")), 101)}
    steps = env["maintenance.stage"].search([], order="sequence")
    for name, thing, who, step, stars, when, todo in (
            ("Strange noise in front", "Delivery van", ["Theo"], 0, 3, 1, ("call", -1, "Call the garage")), ("Yearly check", "Greenhouse heater", ["Owen"], 0, 1, 4, ("todo", 4, "Be there at nine")),
            ("Drawer sticks", "Cash register", [], 0, 0, False, None), ("Replace the filter", "Water pump", ["Owen"], 1, 2, 0, ("todo", 0, "Get a new filter")),
            ("Belt slips", "Potting machine", [], 0, 2, 2, None), ("Change the oil", "Delivery van", ["Theo"], 1, 0, 0, ("todo", 1, "Bring it at eight")),
            ("Left fork is bent", "Forklift", ["Theo"], 0, 1, 6, ("email", 3, "Ask for a price")), ("Leak at the valve", "Water pump", ["Owen"], 2, 1, -4, None)):
        request = env["maintenance.request"].create({
            "name": name, "equipment_id": things[thing], "user_ids": [(6, 0, [users[one].id for one in who])], "stage_id": steps[step].id, "priority": str(stars),
            "maintenance_type": "preventive" if name in ("Yearly check", "Change the oil") else "corrective",
            "schedule_date": when is not False and at(when, 9), "schedule_end": when is not False and at(when, 11)})
        if todo:
            plan(request, *todo, who[0] if who else "Alex")

if has("hr.applicant"):
    jobs = {name: env["hr.job"].create({"name": name, "department_id": departments[where].id, "no_of_recruitment": people, "recruiter_id": staff["Dana"].id}).id for name, where, people in (
        ("Plant care, summer", "Greenhouse", 3), ("Cashier, weekends", "Shop", 1), ("Delivery driver", "Deliveries", 1))}
    steps = env["hr.recruitment.stage"].search([], order="sequence")
    for number, (name, job, step, stars, how, todo) in enumerate((
            ("Mia Thornton", "Plant care, summer", 0, 1, "normal", ("call", 0, "First call")), ("Jonas Weller", "Plant care, summer", 0, 0, "normal", ("email", 1, "Ask for a resume")),
            ("Ava Lindgren", "Plant care, summer", 1, 2, "done", ("meeting", 2, "Show the greenhouse")), ("Caleb Frost", "Plant care, summer", 2, 2, "waiting", ("call", -2, "Did it go well?")),
            ("Sofia Marin", "Plant care, summer", 2, 3, "done", ("todo", 0, "Write the offer")), ("Ben Okafor", "Cashier, weekends", 0, 1, "normal", None),
            ("Hazel Quinn", "Cashier, weekends", 1, 1, "blocked", ("call", -4, "Can she work on Sundays?")), ("Leo Hartmann", "Cashier, weekends", 2, 2, "normal", ("meeting", 3, "Try the register")),
            ("Nina Castillo", "Delivery driver", 0, 0, "normal", None), ("Omar Haddad", "Delivery driver", 1, 3, "done", ("meeting", 1, "Drive the van")))):
        applicant = env["hr.applicant"].with_context(tracking_disable=True).create({  # without the welcome email
            "partner_name": name, "job_id": jobs[job], "stage_id": steps[step].id, "priority": str(stars), "kanban_state": how, "recruiter_id": staff["Dana"].id,
            "email_from": f"{name.split()[0].lower()}@{name.split()[1].lower()}.example", "partner_phone": f"(312) 555-01{number + 70}"})
        if todo:
            plan(applicant, *todo, "Dana")

if has("hr.leave"):
    # Entered with its answer, like Odoo does it when it moves days off itself: then it sends no e-mails about them.
    mine = env(user=boss.id, context={**env.context, "allowed_company_ids": company.ids, "leave_fast_create": True, "leave_skip_state_check": True})
    kinds = mine["hr.work.entry.type"].search([("requires_allocation", "=", False)])
    kind = kinds.filtered(lambda one: "npaid" in one.name or "without pay" in one.name)[:1] or kinds[:1]
    for who, begin, end, answer in (("Owen", 5, 6, "validate"), ("Lena", 9, 11, "confirm"), ("Theo", 3, 3, "confirm"), ("Priya", 14, 18, "validate"), ("Dana", 21, 22, "confirm"), ("Theo", 12, 12, "refuse")):
        mine["hr.leave"].create({"employee_id": staff[who].id, "work_entry_type_id": kind.id, "request_date_from": day(begin), "request_date_to": day(end), "state": answer})

if has("calendar.event"):
    for name, number, hour, who in (
            ("Morning round", 0, 8, ["Dana", "Owen", "Priya"]), ("Walk over the building site", 0, 14, ["Alex"]), ("Plan next week", 1, 9, ["Alex", "Dana"]),
            ("Seed supplier", 2, 11, ["Priya", "Dana"]), ("Look at the roof garden", 3, 10, ["Dana"]), ("Team lunch", 4, 12, list(users))):
        env["calendar.event"].create({
            "name": name, "start": at(number, hour), "stop": at(number, hour + 1), "user_id": boss.id, "partner_ids": [(6, 0, [users[one].partner_id.id for one in who])]})

env.cr.commit()
print("Ready. Log in and open CRM, then Project > Tasks. For before and after: your picture at the top right > Tidy screens.")
