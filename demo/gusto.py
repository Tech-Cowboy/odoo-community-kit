"""A made-up garden center, Juniper Lane Nursery, whose people clock in and get paid every two weeks. Only for an empty test database.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d payday --http-port 8099' < demo/gusto.py

It leaves two things to put right in the last pay period, as it happens: Lena forgot to clock out on Saturday, and Theo forgot it overnight.
"""
from datetime import UTC, date, datetime, time, timedelta
from random import Random
from zoneinfo import ZoneInfo

ZONE = "America/Chicago"
today = datetime.now(ZoneInfo(ZONE)).date()
# The practice payroll counts its two weeks from this Monday as well, so both have the same pay periods.
since = date(2026, 1, 5)
running = since + timedelta(days=(today - since).days // 14 * 14)  # the pay period that we are in
last, before, oldest = (running - timedelta(days=14 * number) for number in (1, 2, 3))

assert not env["hr.attendance"].search_count([]), "This database already has attendances. Use an empty one."
company, boss = env.company, env.ref("base.user_admin")
company.write({"name": "Juniper Lane Nursery", "tz": ZONE, "pay_rule": "week", "pay_week_start": "1", "pay_period": "two_weeks"})
boss.write({"name": "Alex Juniper", "email": "alex@juniperlane.example", "tz": ZONE, "tour_enabled": False})  # no welcome tour in the way
env = env(context={**env.context, "tz": ZONE})


def person(name, job, user):
    hired = {"date_version": since, "contract_date_start": since}  # their working schedule counts from here
    return env["hr.employee"].create({"name": name, "job_title": job, "user_id": user.id, "work_email": user.email, "tz": ZONE, **hired})


person("Alex Juniper", "Owner", boss)
people = {}
for name, job in (("Dana Whitlock", "Nursery manager"), ("Owen Pryce", "Greenhouse lead"), ("Lena Marsh", "Cashier"),
                  ("Theo Banks", "Delivery driver"), ("Priya Nand", "Plant care")):
    first, login = name.split()[0], name.split()[0].lower() + "@juniperlane.example"
    rights = env.ref("base.group_user") + (env.ref("pay_sheets.group_pay_manager") if first == "Dana" else env["res.groups"])
    user = env["res.users"].with_context(no_reset_password=True).create(
        {"name": name, "login": login, "email": login, "tz": ZONE, "group_ids": [(6, 0, rights.ids)]})
    people[first] = person(name, job, user)


# ---------------------------------------------------------------- the clock
def stored(day, clock):
    """8:05 on the wall in Chicago, as the database keeps it."""
    return datetime.combine(day, time.fromisoformat(clock), ZoneInfo(ZONE)).astimezone(UTC).replace(tzinfo=None)


def clock(who, day, *times):
    """clock("Owen", monday, "08:00", "12:00", "12:30", "16:30"): in, out for lunch, in again, out. None is a clock-out that was forgotten."""
    for start, stop in zip(times[::2], times[1::2]):
        until = stop and stored(day + timedelta(days=1 if stop < start else 0), stop)
        env["hr.attendance"].create({"employee_id": people[who].id, "check_in": stored(day, start), "check_out": until})


usual = {  # weekday, Monday is 0: when they work
    "Dana": {day: ("08:00", "12:00", "12:35", "16:30") for day in range(5)},
    "Owen": {day: ("07:00", "11:30", "12:05", "15:30") for day in range(5)},
    "Lena": {day: ("09:00", "13:00", "13:35", "17:30") for day in range(1, 6)},
    "Theo": {day: ("07:30", "12:00", "12:35", "16:00") for day in range(5)},
    "Priya": {0: ("08:00", "13:00"), 2: ("08:00", "13:00"), 4: ("08:00", "14:00")},
}
special = {  # (who, day of the last pay period, its first Monday is 0)
    ("Theo", -10): (), ("Priya", 7): (), ("Dana", 11): (),  # time off, see below
    ("Owen", 3): ("07:00", "12:00", "13:00", "19:40"),  # the heating in the greenhouse failed
    ("Owen", 8): ("06:30", "11:30", "12:00", "17:15"),
    ("Theo", 9): ("07:30", "12:00", "12:30", "06:55"),  # went home, and clocked out the next morning
    ("Theo", 10): ("07:26", "12:00", "12:30", "16:00"),
    ("Lena", 12): ("09:00", "13:00", "13:30", None),  # Saturday, never clocked out
}
chance = Random(7)  # the same minutes every time this runs


def about(clock_time):
    """Nobody presses the button on the minute."""
    moment = datetime.combine(since, time.fromisoformat(clock_time)) + timedelta(minutes=chance.randint(-3, 3))
    return moment.strftime("%H:%M")


for day in (oldest + timedelta(days=one) for one in range((today - oldest).days)):
    for who, week in usual.items():
        if (who, (day - last).days) in special:
            clock(who, day, *special[who, (day - last).days])
        elif day.weekday() in week and not (who == "Lena" and day >= running):  # she is still clocked in since Saturday
            clock(who, day, *map(about, week[day.weekday()]))

# ---------------------------------------------------------------- time off
kinds = env["hr.work.entry.type"].search([("requires_allocation", "=", False), ("count_as", "=", "absence")], order="id")
paid, sick = kinds[:2]
paid.name, sick.name = "Paid time off", "Sick time"
for who, day, kind in (("Dana", last + timedelta(days=11), paid), ("Priya", last + timedelta(days=7), sick), ("Theo", before + timedelta(days=4), paid)):
    leave = env["hr.leave"].create({"employee_id": people[who].id, "work_entry_type_id": kind.id, "request_date_from": day, "request_date_to": day})
    leave.sudo().write({"state": "validate"})

# ---------------------------------------------------------------- the two pay periods before, approved long ago
dana = people["Dana"].user_id
for first in (oldest, before):
    sheet = env["pay.sheet"].create({"first": first, "last": first + timedelta(days=13)})
    sheet.sudo().write({"state": "approved", "approved_by_id": dana.id, "approved_on": stored(first + timedelta(days=14), "09:10")})

env.cr.commit()
print(f"Ready. Open Pay Sheets, press New, and work out the hours for {last:%B %-d} to {last + timedelta(days=13):%B %-d}.")
