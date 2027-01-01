"""A made-up garden center, Juniper Lane Nursery, with thirteen people and the notices of the last weeks. Only for an empty test database.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/notices.py

Nobody gets an email or a text from this: what is in here counts as sent, all addresses end in .example, and texts are on practice.
"""
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

CHICAGO = ZoneInfo("America/Chicago")
today = datetime.now(CHICAGO).date()


def at(ahead, hour, minute=0):
    """A day from today on, on the clock of the nursery, the way Odoo stores it."""
    return datetime.combine(today + timedelta(days=ahead), time(hour, minute), CHICAGO).astimezone(UTC).replace(tzinfo=None)


assert not env["hr.employee"].search_count([("active", "in", (True, False))]), "This database already has employees. Use an empty one."
company, boss = env.company, env.ref("base.user_admin")
company.write({"name": "Juniper Lane Nursery", "email": "office@juniperlane.example", "phone": "(512) 555-0100", "country_id": env.ref("base.us").id, "tz": "America/Chicago", "notice_texts": "practice"})
boss.write({"name": "Alex Juniper", "email": "alex@juniperlane.example", "tz": "America/Chicago"})
if "odoobot_state" in env["res.users"]:
    boss.odoobot_state = "disabled"

rooms = {name: env["hr.department"].create({"name": name, "company_id": company.id}) for name in ("Office", "Greenhouse", "Shop", "Deliveries")}
users, people = {"Alex": boss}, {}
# Theo and Caleb have no login. Caleb is so new that nobody has asked him for an email address yet.
for name, job, room, login in (
    ("Alex Juniper", "Owner", "Office", True), ("Dana Whitlock", "Nursery manager", "Office", True),
    ("Owen Pryce", "Greenhouse lead", "Greenhouse", True), ("Priya Nand", "Plant care", "Greenhouse", True),
    ("Ines Calder", "Plant care", "Greenhouse", True), ("Jonah Reyes", "Watering", "Greenhouse", True),
    ("Lena Marsh", "Cashier", "Shop", True), ("Sam Okafor", "Cashier", "Shop", True),
    ("Ruth Kessler", "Gift shop", "Shop", True), ("Nora Field", "Garden advice", "Shop", True),
    ("Theo Banks", "Delivery driver", "Deliveries", False), ("Marcus Bell", "Delivery driver", "Deliveries", True),
    ("Caleb Stone", "Yard help", "Deliveries", False),
):
    first = name.split()[0]
    email = f"{first.lower()}@juniperlane.example"
    if login and first != "Alex":
        # Dana looks after the people, so she writes the notices. The others only see their own.
        group = env.ref("hr.group_hr_user" if first == "Dana" else "base.group_user")
        users[first] = env["res.users"].with_context(no_reset_password=True).create({"name": name, "login": email, "email": email, "tz": "America/Chicago", "group_ids": [(6, 0, group.ids)]})
        if "odoobot_state" in users[first]:
            users[first].odoobot_state = "disabled"
    people[first] = env["hr.employee"].create({
        "name": name, "job_title": job, "department_id": rooms[room].id, "user_id": users[first].id if login else False, "work_email": email if first != "Caleb" else False, "tz": "America/Chicago"})

# Four of them said yes to texts: three on their own page, and Theo told Dana.
for number, (first, by) in enumerate({"Owen": "Owen", "Priya": "Priya", "Marcus": "Marcus", "Theo": "Dana"}.items(), 121):
    people[first].write({"notice_number": f"+15125550{number}", "notice_yes_on": at(-40, 9, number - 100), "notice_yes_by_id": users[by].id, "mobile_phone": f"(512) 555-0{number}"})

notices = env["staff.notice"].with_user(users["Dana"]).with_context(allowed_company_ids=company.ids)


def sent(when, values):
    """Written and sent by Dana with the same button as on the screen. Then the clock is turned back to when it was."""
    notice = notices.create(values)
    notice.action_send()
    backdate(notice, when)
    return notice


def backdate(notice, when):
    env.flush_all()
    open_lines = notice.sudo().reader_ids.filtered(lambda line: line.current and not line.read_on)
    open_lines.filtered("told_on").told_on = when  # nothing reaches Caleb, so nobody has told him
    for message in open_lines.message_ids:
        message.write({"state": "sent", "address": message.reader_id.employee_id.work_email} if message.way == "email" else {"state": "practice"})
    if notice.version_id.number == 1:
        notice.sudo().start = when
    env.flush_all()
    env.cr.execute("UPDATE staff_notice_version SET create_date = %s WHERE id = %s", [when, notice.version_id.id])
    env.invalidate_all()


def read(notice, **times):
    """Who confirmed it, and when. People without a login used the link."""
    for first, (ahead, hour, minute) in times.items():
        line = notice.sudo().reader_ids.filtered(lambda line: line.current and line.employee_id == people[first])
        line.write({"read_on": at(ahead, hour, minute), "read_how": "odoo" if first in users else "link", "read_as": users[first].login if first in users else False})


# ------------------------------------------------------------ over, and everybody had read it
paving = sent(at(-19, 8, 10), {
    "name": "No parking behind the shop on Thursday and Friday", "until": at(30, 18),
    "body": "The lot behind the shop gets new paving. Please park along the fence on the east side.\nCustomers keep the front lot."})
read(paving, Alex=(-19, 8, 31), Owen=(-19, 8, 22), Priya=(-19, 9, 5), Ines=(-19, 8, 47), Jonah=(-19, 12, 14), Lena=(-19, 8, 58), Sam=(-19, 9, 40),
     Ruth=(-18, 8, 3), Nora=(-19, 10, 26), Theo=(-19, 8, 19), Marcus=(-19, 17, 52), Caleb=(-18, 7, 45))
paving.sudo().until = at(-14, 18)

# ------------------------------------------------------------ changed: two of the shop had confirmed the first words
short_day = f"{today + timedelta(days=3):%A}"
hours = sent(at(-2, 9, 5), {
    "name": f"We close at 4 PM on {short_day}", "who": "departments", "department_ids": [(6, 0, rooms["Shop"].ids)], "until": at(3, 20),
    "body": "The last customers pay by 4. Please tell people when they call, and hang the sign on the front door in the morning."})
read(hours, Lena=(-2, 9, 30), Ruth=(-2, 11, 12))
hours.action_change()
hours.write({"name": f"We close at 3 PM on {short_day}", "body": "The last customers pay by 3. Please tell people when they call, and hang the sign on the front door in the morning."})
hours.action_send_change()
backdate(hours, at(-1, 16, 20))
read(hours, Ruth=(-1, 16, 41))

# ------------------------------------------------------------ running, until the Monday after: nine of twelve
monday = next(ahead for ahead in range(3, 10) if (today + timedelta(days=ahead)).weekday() == 0)
gate = sent(at(-1, 7, 40), {
    "name": "The back gate stays locked this week", "until": at(monday, 20), "by_text": True,
    "body": "The lock is new, and only Owen and I have a key so far.\n\nPlease use the front gate, also for deliveries. If you find the back gate open, close it and call me."})
read(gate, Alex=(-1, 7, 52), Owen=(-1, 7, 44), Priya=(-1, 8, 9), Ines=(-1, 8, 15), Sam=(-1, 9, 2), Ruth=(-1, 9, 21), Nora=(-1, 12, 6), Theo=(-1, 7, 58), Marcus=(-1, 8, 33))

# ------------------------------------------------------------ planned, and a draft
notices.create({
    "name": "The trees come tomorrow at 7", "who": "departments", "department_ids": [(6, 0, (rooms["Greenhouse"] + rooms["Deliveries"]).ids)], "start": at(2, 15), "until": at(3, 12),
    "body": "Two trucks with 140 trees. Please bring gloves, and keep the yard in front of the greenhouse free."}).action_send()
notices.create({"name": "Tell me your size for the new shirts", "body": "They come in green. Write me your size until the end of the month.", "until": False, "by_email": False})

env.cr.commit()
print("Ready. Dana writes the notices, everybody else reads them. Give the users a password in Settings > Users, and sign in as Dana.")
