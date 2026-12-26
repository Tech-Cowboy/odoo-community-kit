"""A made-up garden center, Juniper Lane Nursery, to try the home screen and the phone bar with. Only for an empty test database.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/home_screen.py
"""
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

assert not env["crm.lead"].search_count([]) and not env["project.project"].search_count([]), "This database has data already. Use an empty one."

company, boss = env.company, env.ref("base.user_admin")
company.name = "Juniper Lane Nursery"
boss.write({"name": "Alex Juniper", "tz": "America/Chicago", "signature": "Alex Juniper"})
boss.partner_id.email = "alex@juniperlane.example"
chicago = ZoneInfo("America/Chicago")
today = datetime.now(chicago).date()


def day(number):
    return today + timedelta(days=number)


def at(number, hour):
    """This hour in Chicago, as Odoo stores it: in UTC."""
    return datetime.combine(day(number), time(hour), chicago).astimezone(UTC).replace(tzinfo=None)


# ---- the team --------------------------------------------------------------------------------------------------------------------------
# Lena only clocks in and out, so she has two apps. The others have what they work with.
clock = ["hr_attendance.group_hr_attendance_own"]
office = clock + ["base.group_partner_manager", "project.group_project_user"]
sales = office + ["sales_team.group_sale_salesman_all_leads", "project.group_project_manager"]
users = {"Alex": boss}
env["hr.employee"].create({"name": boss.name, "job_title": "Owner", "user_id": boss.id})
for name, job, groups in (("Dana Whitlock", "Nursery manager", sales), ("Owen Pryce", "Greenhouse lead", office), ("Lena Marsh", "Cashier", clock),
                          ("Theo Banks", "Delivery driver", office), ("Priya Nand", "Plant care", office)):
    login = name.split()[0].lower() + "@juniperlane.example"
    users[name.split()[0]] = user = env["res.users"].with_context(no_reset_password=True).create({
        "name": name, "login": login, "email": login, "tz": "America/Chicago",
        "group_ids": [(6, 0, [env.ref(group).id for group in ["base.group_user", *groups]])]})
    env["hr.employee"].create({"name": name, "job_title": job, "user_id": user.id, "work_email": login})

# ---- customers and what they want ------------------------------------------------------------------------------------------------------
customers = {}
for number, (name, contact, city) in enumerate((
        ("Harper Lane School", "Nora Bell", "Springfield"),
        ("Maple Street Cafe", "Sam Ortega", "Springfield"),
        ("Cedar Hill Senior Center", "Grace Lindqvist", "Cedar Hill"),
        ("Riverside Community Garden", "Ivy Okafor", "Riverside"),
        ("Hartman Landscaping", "Miles Hartman", "Cedar Hill"))):
    domain = name.lower().replace(" ", "") + ".example"
    customers[name] = env["res.partner"].create({"name": name, "is_company": True, "city": city, "email": f"office@{domain}", "phone": f"555-01{40 + number}"})
    env["res.partner"].create({
        "name": contact, "parent_id": customers[name].id, "email": f"{contact.split()[0].lower()}@{domain}", "phone": f"555-01{60 + number}"})

leads = {}
for name, customer, who, worth in (
        ("Herb garden for Harper Lane School", "Harper Lane School", "Alex", 2400),
        ("Planters for the terrace", "Maple Street Cafe", "Alex", 1350),
        ("Raised beds for the courtyard", "Cedar Hill Senior Center", "Dana", 5200),
        ("Trees along the driveway", "Hartman Landscaping", "Dana", 7800)):
    leads[name] = env["crm.lead"].create({
        "name": name, "type": "opportunity", "partner_id": customers[customer].id, "user_id": users[who].id, "expected_revenue": worth})

# ---- the work --------------------------------------------------------------------------------------------------------------------------
steps = env["project.task.type"].create([
    {"name": "To do", "sequence": 1}, {"name": "Working on it", "sequence": 2}, {"name": "Done", "sequence": 3, "fold": True}])
greenhouse, weekend = (
    env["project.project"].create({"name": name, "user_id": users[who].id, "privacy_visibility": "employees", "type_ids": [(6, 0, steps.ids)]})
    for name, who in (("New greenhouse", "Owen"), ("Open house weekend", "Dana")))
for name, project, who, end in (
        ("Order the glass", greenhouse, "Alex", 0), ("Pour the foundation", greenhouse, "Owen", 1), ("Set up irrigation", greenhouse, "Owen", 9),
        ("Pick up the frame", greenhouse, "Theo", 0), ("Choose the music", weekend, "Alex", -2), ("Invite the neighbors", weekend, "Dana", 3),
        ("Print price tags", weekend, "Priya", 4), ("Deliver ferns to Harper Lane School", weekend, "Theo", 0),
        ("Water the seedlings twice a day", weekend, "Priya", 6)):
    env["project.task"].create({
        "name": name, "project_id": project.id, "user_ids": [(6, 0, users[who].ids)], "date_deadline": at(end, 17), "stage_id": steps[0].id})
# one's own, without a project
for name, who, end in (("Call the seed supplier", "Alex", 0), ("Renew the van insurance", "Alex", 5), ("Wash the van", "Theo", 0)):
    env["project.task"].with_user(users[who]).create({"name": name, "user_ids": [(6, 0, users[who].ids)], "date_deadline": at(end, 18)})
for name, number, hour in (("Walk through the greenhouse", 1, 9), ("Harper Lane School visits us", 3, 10), ("Team lunch", 5, 12)):
    env["calendar.event"].with_user(boss).create({
        "name": name, "start": at(number, hour), "stop": at(number, hour + 1), "partner_ids": [(6, 0, (users["Alex"] + users["Dana"]).partner_id.ids)]})

heater, pump, van = env["maintenance.equipment"].create([{"name": name} for name in ("Greenhouse heater", "Watering pump", "Delivery van")])
leak = env["maintenance.request"].create({"name": "Pump is leaking", "equipment_id": pump.id, "user_ids": [(6, 0, boss.ids)]})
env["survey.survey"].create({"title": "How was your visit?"})

# ---- what waits for Alex today -----------------------------------------------------------------------------------------------------------
for record, kind, what, number in (
        (leads["Herb garden for Harper Lane School"], "todo", "Send the offer", -1),
        (leads["Planters for the terrace"], "call", "Call Sam about the planters", 0),
        (customers["Riverside Community Garden"], "call", "Ask about the spring order", 0), (leak, "todo", "Order a new seal", 0)):
    record.activity_schedule(f"mail.mail_activity_data_{kind}", day(number), what, user_id=boss.id)

for user in users.values():
    user.odoobot_state = "disabled"  # otherwise Odoo's robot says hello to everybody
for member in env["discuss.channel.member"].search([]):
    member._mark_as_read(max(member.channel_id.message_ids.ids, default=0))
for who, to, text in (
        ("Owen", "Alex", "The frame for the greenhouse is ready."),
        ("Dana", "Alex", "The tulip bulbs are here, 40 boxes. Can you look at them before noon?"),
        ("Dana", "Theo", "The school expects the ferns at three.")):
    chat = env["discuss.channel"].with_user(users[who])._get_or_create_chat(users[to].partner_id.ids)
    chat.message_post(body=text, message_type="comment", subtype_xmlid="mail.mt_comment")

env.cr.commit()
print("Ready. Log in as admin: the home screen opens, and something waits behind Discuss, CRM, Project, To-do, Contacts and Maintenance.")
