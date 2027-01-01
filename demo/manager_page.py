"""A made-up garden center, Juniper Lane Nursery, on a morning when something waits in every app. Only for an empty test database.

It fills the apps that are there: Time Off, Attendances, CRM, Project, Purchase, Maintenance, and from this repository Week Schedule, Easy Repairs,
Staff Expenses and Staff Papers. What isn't installed is left out.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/manager_page.py
"""
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("America/Chicago")
now = datetime.now(ZONE)
today = now.date()


def day(ahead):
    return today + timedelta(days=ahead)


def workday(ahead):
    """The next Monday to Friday from there on. Time off on a weekend has no hours."""
    found = day(ahead)
    return found + timedelta(days=max(0, 7 - found.weekday()) % 7 if found.weekday() > 4 else 0)


wedding = next(date for date in map(day, range(8, 15)) if date.weekday() < 3)  # Owen wants to be away then: three days without a weekend


def at(date, hour, minute=0):
    return datetime.combine(date, time(hour, minute), ZONE).astimezone(UTC).replace(tzinfo=None)


def has(model):
    return model in env


if has("hr.employee"):
    assert not env["hr.employee"].search_count([("active", "in", (True, False))]), "This database already has employees. Use an empty one."
assert env["res.users"].search_count([("share", "=", False)]) < 3, "This database already has users. Use an empty one."
company, boss = env.company, env.ref("base.user_admin")
company.write({"name": "Juniper Lane Nursery", "email": "hello@juniperlane.example", "phone": "555-0100"})
boss.write({"name": "Alex Juniper", "email": "alex@juniperlane.example", "tz": "America/Chicago", "notification_type": "inbox"})

# ------------------------------------------------------------ people. Dana looks after everything, Owen after half of it, the others after nothing
RIGHTS = {
    "Dana": ("manager_page.group_manager", "hr.group_hr_user", "hr_holidays.group_hr_holidays_user", "hr_attendance.group_hr_attendance_user",
             "sales_team.group_sale_salesman_all_leads", "project.group_project_manager", "purchase.group_purchase_manager",
             "maintenance.group_equipment_manager", "event.group_event_user"),
    "Owen": ("manager_page.group_manager", "project.group_project_user", "maintenance.group_equipment_manager"),
    "Lena": ("sales_team.group_sale_salesman", "project.group_project_user"),
    "Priya": ("project.group_project_user",),
    "Theo": ("project.group_project_user",),
}
JOBS = {"Alex Juniper": "Owner", "Dana Whitlock": "Nursery manager", "Owen Pryce": "Greenhouse lead", "Lena Marsh": "Cashier",
        "Theo Banks": "Delivery driver", "Priya Nand": "Plant care"}
users, people = {"Alex": boss}, {}
for name, job in JOBS.items():
    first, login = name.split()[0], name.split()[0].lower() + "@juniperlane.example"
    if first != "Alex":
        names = ("base.group_user", "hr_holidays.group_hr_holidays_employee", *RIGHTS[first])
        groups = [group.id for group in (env.ref(right, raise_if_not_found=False) for right in names) if group]
        users[first] = env["res.users"].with_context(no_reset_password=True).create({
            "name": name, "login": login, "email": login, "tz": "America/Chicago", "notification_type": "inbox", "group_ids": [(6, 0, groups)]})
    if has("hr.employee"):
        people[first] = env["hr.employee"].create({
            "name": name, "job_title": job, "user_id": users[first].id, "work_email": login, "tz": "America/Chicago"})
if "odoobot_state" in env["res.users"]:
    env["res.users"].search([]).odoobot_state = "disabled"  # no chat with the bot in the message counter
if "tour_enabled" in env["res.users"]:
    env["res.users"].search([]).tour_enabled = False  # no drops that offer a tour


def by(who, records):  # what somebody does goes through the same rights as on the screen
    return records.with_user(users[who]).with_context(allowed_company_ids=company.ids, tz="America/Chicago")


def came(records, ahead, hour=9):
    """They weren't all written down at this moment."""
    moment = min(at(day(ahead), hour), datetime.now(UTC).replace(tzinfo=None))
    env.flush_all()
    env.cr.execute(f'UPDATE "{records._table}" SET create_date = %s WHERE id IN %s', (moment, tuple(records.ids)))
    env.invalidate_all()


# ------------------------------------------------------------ the week: who works when, and two shifts that nobody has
if has("week.shift"):
    def shift(what, ahead, start, stop, who="", **more):
        env["week.shift"].create({"name": what, "start": at(day(ahead), start), "stop": at(day(ahead), stop),
                                  "employee_ids": [(6, 0, people[who].ids if who else [])], **more})

    away = (wedding - today).days
    for who, what, start, stop, days in (("Theo", "Deliveries", 7, 15, (-1, 3)), ("Owen", "Greenhouse", 7, 15, (0, 2, away, away + 1)),
                                         ("Priya", "Watering", 7, 13, (0, 2, away)), ("Dana", "Office", 8, 16, (0,))):
        for ahead in days:
            shift(what, ahead, start, stop, who)
    shift("Register", 2, 9, 14, needed=1, note="Lena is on vacation")
    shift("Market stand", 5, 8, 13, "Theo", needed=2)

# ------------------------------------------------------------ clocks. Theo forgot his yesterday
if has("hr.attendance"):
    morning = (now - datetime.combine(today, time(), ZONE)).total_seconds() / 60
    env["hr.attendance"].create({"employee_id": people["Theo"].id, "check_in": at(day(-1), 6, 58)})
    for who, minute in (("Owen", 7 * 60 - 4), ("Priya", 7 * 60 + 3), ("Dana", 7 * 60 + 52)):
        minute = int(min(minute, max(1, morning - 480 + minute)))  # very early in the morning they came a few minutes ago
        env["hr.attendance"].create({"employee_id": people[who].id, "check_in": at(today, minute // 60, minute % 60)})

# ------------------------------------------------------------ time off
if has("hr.leave"):
    kind = env["hr.work.entry.type"].create({
        "name": "Vacation", "code": "NURSERY", "count_as": "absence", "requires_allocation": False, "leave_validation_type": "hr",
        "request_unit": "day", "country_id": False})
    env["hr.employee"].search([]).write({"leave_manager_id": users["Dana"].id, "hr_responsible_id": users["Dana"].id})

    def off(who, first, last, why):
        return by(who, env["hr.leave"]).create({
            "employee_id": people[who].id, "work_entry_type_id": kind.id, "request_date_from": first, "request_date_to": last, "name": why})

    by("Dana", off("Lena", workday(-3), workday(4), "Skiing")).action_approve()
    came(off("Owen", wedding, wedding + timedelta(days=2), "My sister gets married"), -2)
    came(off("Priya", workday(4), workday(4), "Moving to the new apartment"), -1)

# ------------------------------------------------------------ expenses and papers
if has("staff.cost"):
    company.cost_rate = 0.4  # a made-up rate, not the official one
    for who, what, ahead, more in (
            ("Theo", "Straps for the van", -3, {"price": 31.8, "note": "The old ones were torn. The receipt is in the van"}),
            ("Priya", "Seedlings to the lake houses", -2, {"kind": "drove", "distance": 38, "note": "The van was in the shop"})):
        by(who, env["staff.cost"]).create({"name": what, "date": day(ahead), **more}).action_send()
if has("staff.paper"):
    paper = by("Dana", env["staff.paper"]).create({
        "name": "Working safely in the greenhouse",
        "body": "<p>Wear closed shoes. Roll up the hoses. Only Owen and Dana open the electric cabinet.</p>"})
    for who in ("Alex", "Dana", "Owen", "Lena"):
        env["staff.paper.sign"].create({"paper_id": paper.id, "employee_id": people[who].id, "state": "signed", "signed_name": people[who].name,
                                        "signed_by_id": users[who].id, "signed_on": at(day(-6), 15), "fingerprint": paper.fingerprint})
    paper.action_ask()
    paper.sudo().sign_ids.filtered(lambda sign: sign.state == "open").reminded_on = day(-6)

# ------------------------------------------------------------ customers
if has("crm.lead"):
    leads = env["crm.lead"].with_context(mail_create_nosubscribe=True)
    for name, who, phone, amount, ahead, words in (
            ("Twelve big pots for a new cafe", "Rosa Field", "555-0142", 1800, -3,
             "We open in three weeks and would love something green in front of the door. Can somebody come by and measure?"),
            ("Hedge along a driveway", "Martin Cole", "555-0177", 950, 0, "About 60 feet. Evergreen, please, and not too much work.")):
        first, last = who.lower().split()
        came(leads.create({
            "name": name, "contact_name": who, "phone": phone, "email_from": f"{first}@{last}.example", "expected_revenue": amount,
            "description": f"<p>{words}</p>", "user_id": False, "type": "opportunity"}), ahead, 8)
    for name, who, amount, step, ahead in (("Rooftop garden for an office", "Harper Lane", 4200, "Send the offer", -2),
                                           ("Herb bed for a restaurant", "Jonas Webb", 640, "Call back about the soil", -1)):
        lead = leads.create({
            "name": name, "contact_name": who, "expected_revenue": amount, "user_id": users["Lena"].id, "type": "opportunity"})
        lead.activity_schedule("mail.mail_activity_data_call" if "Call" in step else "mail.mail_activity_data_todo",
                               date_deadline=day(ahead), summary=step, user_id=users["Lena"].id)

# ------------------------------------------------------------ tasks
if has("project.task"):
    spring = env["project.project"].create({"name": "Spring opening", "user_id": users["Dana"].id, "privacy_visibility": "employees"})
    house = env["project.project"].create({"name": "Greenhouse", "user_id": users["Owen"].id, "privacy_visibility": "employees"})
    for name, project, who, ahead, hour in (
            ("Cover the citrus trees against the frost", house, "Owen", -1, 17), ("Order the labels for the spring plants", spring, "Lena", -3, 12),
            ("Write the care card for orchids", spring, "", 6, 17), ("Test the new watering plan", house, "Priya", 1, 17),
            ("Pictures for the spring flyer", spring, "Lena", 3, 17), ("Sharpen the pruning shears", house, "Theo", 3, 12),
            ("Count the seed trays", house, "Priya", 4, 12)):
        env["project.task"].create({
            "name": name, "project_id": project.id, "date_deadline": at(day(ahead), hour), "user_ids": [(6, 0, users[who].ids if who else [])]})

# ------------------------------------------------------------ broken equipment
if has("maintenance.request"):
    team = env["maintenance.team"].search([], limit=1) or env["maintenance.team"].create({"name": "Repairs"})
    team.write({"name": "Repairs", "member_ids": [(6, 0, (users["Owen"] | users["Theo"] | users["Dana"]).ids)]})
    machines = env["maintenance.equipment"]
    for name, machine, place, who, priority, ahead in (
            ("The water pump leaks and is very loud", "Water pump", "greenhouse 2", "Priya", "3", 0),
            ("The heater goes off at night", "Heater", "greenhouse 1", "Theo", "1", -2)):
        machine = machines.create({
            "name": machine, "maintenance_team_id": team.id, "technician_user_id": False, **({"place": place} if "place" in machines else {})})
        broken = by(who, env["maintenance.request"]).create({
            "name": name, "equipment_id": machine.id, "maintenance_team_id": team.id, "priority": priority, "user_ids": False}).sudo()
        broken.user_ids = False
        came(broken, ahead, 7)

# ------------------------------------------------------------ orders
if has("purchase.order"):
    def buy(shop, ahead, lines, confirm=False, written=0):
        partner = env["res.partner"].create({"name": shop, "is_company": True, "email": f"orders@{shop.split()[0].lower()}.example"})
        order = by("Dana", env["purchase.order"]).create({"partner_id": partner.id, "user_id": users["Dana"].id, "order_line": [(0, 0, {
            "product_id": env["product.product"].create({"name": what, "type": "consu", "supplier_taxes_id": False}).id,
            "product_qty": amount, "price_unit": price, "date_planned": at(day(ahead), 11)}) for amount, what, price in lines]})
        if confirm:
            order.button_confirm()
        came(order, written)

    buy("Maple Street Pottery", 6, ((40, "clay pots 12 inch", 9.5), (12, "saucers", 3.25)), written=-1)
    buy("Birchwood Bulbs", -2, ((300, "tulip bulbs", 0.35), (150, "daffodil bulbs", 0.4)), confirm=True, written=-9)
    buy("Lakeside Soil Company", 4, ((60, "bags of potting soil", 7.2),), confirm=True, written=-3)

# ------------------------------------------------------------ Dana's own calendar
if has("calendar.event"):
    for name, ahead, hour in (("Plan the spring opening", 1, 10), ("The glass supplier comes by", 3, 14), ("Coffee with the garden club", 6, 9)):
        by("Dana", env["calendar.event"]).create({
            "name": name, "start": at(day(ahead), hour), "stop": at(day(ahead), hour + 1), "user_id": users["Dana"].id,
            "partner_ids": [(6, 0, users["Dana"].partner_id.ids)]})
    # Alex invites her, and she hasn't said yes yet: for the example in docs/manager-page.md
    env["calendar.event"].with_user(boss).with_context(no_mail_to_attendees=True).create({
        "name": "A second greenhouse?", "start": at(day(2), 15), "stop": at(day(2), 16), "user_id": boss.id,
        "partner_ids": [(6, 0, (boss | users["Dana"]).partner_id.ids)]})
if has("event.event"):
    env["event.event"].create({
        "name": "Winter pruning workshop", "date_begin": at(day(4), 10), "date_end": at(day(4), 12), "date_tz": "America/Chicago"})

env["mail.notification"].search([]).write({"is_read": True})  # nothing unread to start with, and Odoo's welcome in "General" is read
for member in env["discuss.channel.member"].search([]):
    member._mark_as_read(env["mail.message"].search([], order="id desc", limit=1).id)
env.cr.commit()
print("Ready. Open Manager: Dana looks after everything, Owen only sees tasks and repairs, Lena, Theo and Priya don't have the page. "
      "Alex is the admin.")
