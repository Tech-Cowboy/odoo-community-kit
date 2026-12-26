"""A made-up garden center, Juniper Lane Nursery, to try the timelines with. Only for an empty test database.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/timebar.py
"""
from datetime import date, datetime, time, timedelta

env = env(context={**env.context, "mail_auto_subscribe_no_notify": True})  # nobody gets an e-mail about a made-up task
today = date.today()
first = today.replace(day=1) if today.day <= 12 else (today.replace(day=1) + timedelta(days=32)).replace(day=1)  # the month to look at


def day(number):
    return first + timedelta(days=number - 1)


def at(number, hour):  # 6 hours later in UTC: about what a clock in Chicago says
    return datetime.combine(day(number), time(hour)) + timedelta(hours=6)


assert not env["project.task"].search_count([("project_id", "!=", False)]), "This database already has tasks. Use an empty one."
company, boss = env.company, env.ref("base.user_admin")
company.name = "Juniper Lane Nursery"
boss.write({"name": "Alex Juniper", "tz": "America/Chicago"})

users, people = {}, {}
if "hr.employee" in env:
    env["hr.employee"].create({"name": boss.name, "job_title": "Owner", "user_id": boss.id})
rights = [(6, 0, [env.ref("base.group_user").id, env.ref("project.group_project_manager").id])]
for name, job in (("Dana Whitlock", "Nursery manager"), ("Owen Pryce", "Greenhouse lead"), ("Lena Marsh", "Cashier"),
                  ("Theo Banks", "Delivery driver"), ("Priya Nand", "Plant care")):
    login = name.split()[0].lower() + "@juniperlane.example"
    user = env["res.users"].with_context(no_reset_password=True).create(
        {"name": name, "login": login, "email": login, "tz": "America/Chicago", "group_ids": rights})
    users[name.split()[0]] = user
    if "hr.employee" in env:
        people[name.split()[0]] = env["hr.employee"].create({"name": name, "job_title": job, "user_id": user.id, "work_email": login})

stages = env["project.task.type"].create([{"name": "To do", "sequence": 1}, {"name": "Working on it", "sequence": 2}, {"name": "Done", "sequence": 3, "fold": True}])


def project(name, manager, begin, end):
    return env["project.project"].create({
        "name": name, "user_id": users[manager].id, "privacy_visibility": "employees", "type_ids": [(6, 0, stages.ids)],
        "date_start": begin and day(begin), "date": end and day(end)})


spring, house, shop = project("Spring opening", "Dana", 2, 58), project("New greenhouse", "Owen", 5, 80), project("Online shop", "Lena", 12, 70)
project("Autumn catalog", "Priya", False, False)
for name, where, who, begin, end in (
        ("Plan the opening day", spring, ["Dana"], 4, 8), ("Print price tags", spring, ["Lena"], 6, 9), ("Sow the first herbs", spring, ["Priya"], 5, 11),
        ("Repaint the sign", spring, ["Theo"], 4, 6), ("Invite the neighbors", spring, ["Dana"], 18, 21), ("Pot the tomatoes", spring, ["Priya"], 19, 26),
        ("Pour the foundation", house, ["Owen", "Theo"], 7, 11), ("Order the glass", house, ["Owen"], 12, 15), ("Set up irrigation", house, ["Owen"], 20, 27),
        ("Pick up the frame", house, ["Theo"], 14, 15), ("Photograph the plants", shop, ["Lena"], 13, 18), ("Write plant care notes", shop, ["Priya"], 13, 16),
        ("Choose a delivery partner", shop, [], 14, 19), ("Test the checkout", shop, ["Lena"], 25, 28)):
    env["project.task"].create({
        "name": name, "project_id": where.id, "user_ids": [(6, 0, [users[one].id for one in who])],
        "timebar_start": at(begin, 9), "date_deadline": at(end, 17), "stage_id": stages[0].id})

if "hr.leave" in env:
    # Entered with its answer, like Odoo does it when it moves days off itself: then it sends no e-mails about them.
    mine = env(user=boss.id, context={"allowed_company_ids": company.ids, "leave_fast_create": True, "leave_skip_state_check": True})
    kinds = mine["hr.work.entry.type"].search([("requires_allocation", "=", False)])
    kind = kinds.filtered(lambda one: "npaid" in one.name or "without pay" in one.name)[:1] or kinds[:1]
    for who, begin, end, approved in (("Owen", 18, 19, True), ("Lena", 20, 22, True), ("Theo", 25, 27, False)):
        mine["hr.leave"].create({"employee_id": people[who].id, "work_entry_type_id": kind.id, "request_date_from": day(begin), "request_date_to": day(end),
                                 "state": "validate" if approved else "confirm"})

env.cr.commit()
print("Ready. Look at", first.strftime("%B %Y"))
