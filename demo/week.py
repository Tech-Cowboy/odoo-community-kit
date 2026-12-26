"""A made-up garden center, Juniper Lane Nursery, with this week's shifts. Only for an empty test database.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/week.py
"""
from datetime import timedelta

company, boss = env.company, env.ref("base.user_admin")
assert not env["week.shift"].search_count([]), "This database already has shifts. Use an empty one."
company.write({"name": "Juniper Lane Nursery", "tz": "America/Chicago"})
boss.write({"name": "Alex Juniper", "tz": "America/Chicago"})
if not boss.employee_id:
    env["hr.employee"].create({"name": boss.name, "job_title": "Owner", "user_id": boss.id})

people = {}
for name, job in (("Dana Whitlock", "Nursery manager"), ("Owen Pryce", "Greenhouse lead"), ("Lena Marsh", "Cashier"),
                  ("Theo Banks", "Delivery driver"), ("Priya Nand", "Plant care")):
    login = name.split()[0].lower() + "@juniperlane.example"
    user = env["res.users"].with_context(no_reset_password=True).create({"name": name, "login": login, "email": login, "tz": "America/Chicago"})
    people[name.split()[0]] = env["hr.employee"].create({"name": name, "job_title": job, "user_id": user.id, "work_email": login})

week = env["week.schedule"]
sunday = week._today() - timedelta(days=week._today().isoweekday() % 7)
for name, days, begin, end, who, needed, note in (
        ("Till", (1, 2, 4, 5), 9, 17, "Lena", 1, ""), ("Deliveries", (2, 4), 8, 14, "Theo", 1, "Load the van first"),
        ("Plant care", (1, 3, 5), 10, 16, "Priya", 1, ""), ("Till", (6,), 9, 17, "Dana", 2, "Busy day")):
    for day in days:
        env["week.shift"].create({
            "name": name, "note": note, "start": week._at(sunday + timedelta(days=day), begin), "stop": week._at(sunday + timedelta(days=day), end),
            "needed": needed, "employee_ids": [(6, 0, people[who].ids)]})

if "hr.leave" in env:  # Priya is off next Wednesday
    day = sunday + timedelta(days=10)
    kind = env["hr.work.entry.type"].search([("requires_allocation", "=", False), ("request_unit", "=", "day")], limit=1)
    leave = env["hr.leave"].with_context(leave_fast_create=True).create({"employee_id": people["Priya"].id, "work_entry_type_id": kind.id, "request_date_from": day, "request_date_to": day})
    if leave.state != "validate":
        leave.action_approve()

env.cr.commit()
print("Ready:", env["week.shift"].search_count([]), "shifts this week")
