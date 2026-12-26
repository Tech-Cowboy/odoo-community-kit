"""Demo data for Easy Repairs: Juniper Lane Nursery, a made-up plant nursery with things that break.

    docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/repairs.py

For an empty database with easy_repairs, with or without the Employees app. It renames your company, so don't run it where you work."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo.tools import BinaryBytes, file_open

ZONE = ZoneInfo("America/Chicago")

if env["maintenance.equipment"].search_count([]) or env["res.users"].search_count([("login", "=", "owen@juniperlane.example")]):
    raise SystemExit("There is data in this database already. Please use a new one.")


def ago(**how_long):
    return datetime.now() - timedelta(**how_long)


def on_day(days, hour=8):
    """A day from today, at this hour by the clock on the nursery's wall. The database keeps UTC."""
    day = datetime.now(ZONE).date() + timedelta(days=days)
    return datetime.combine(day, time(hour), ZONE).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


def photo(name):
    with file_open(f"easy_repairs/static/demo/{name}.jpg", "rb") as picture:
        return BinaryBytes(picture.read())


# ---- the company and its people --------------------------------------------------------------------------------------------------------
env.company.write({"name": "Juniper Lane Nursery", "phone": "(555) 555-0100", "email": "hello@juniperlane.example"})
if "tz" in env.company._fields:
    env.company.tz = "America/Chicago"
env.ref("base.user_admin").write({"name": "Alex Juniper", "email": "alex@juniperlane.example", "tz": "America/Chicago", "notification_type": "inbox"})
manager = env.ref("maintenance.group_equipment_manager")
people = {"Alex": env.ref("base.user_admin")}
for name, job, more in [
    ("Dana Whitlock", "Nursery manager", manager),
    ("Owen Pryce", "Greenhouse lead", None),
    ("Lena Marsh", "Cashier", None),
    ("Theo Banks", "Delivery driver", None),
    ("Priya Nand", "Plant care", None),
]:
    first = name.split()[0]
    # The role Light is enough to report something. These get the role User, because Odoo hides its Messages menu from Light.
    rights = env.ref("base.group_user") | env.ref("base.group_user_regular") | (more or env["res.groups"])
    # Without a password nobody can log in as them. Messages come into Odoo here, not by email.
    user = env["res.users"].with_context(no_reset_password=True).create({
        "name": name, "login": f"{first.lower()}@juniperlane.example", "email": f"{first.lower()}@juniperlane.example",
        "tz": "America/Chicago", "notification_type": "inbox", "group_ids": rights.ids,
    })
    people[first] = user
    if "hr.employee" in env:
        env["hr.employee"].create({"name": name, "job_title": job, "user_id": user.id, "work_email": user.email})
team = env.ref("maintenance.equipment_team_maintenance")
team.write({"name": "Repairs", "member_ids": [(6, 0, people["Owen"].ids)]})

# ---- what can break ----------------------------------------------------------------------------------------------------------------------
kinds = {name: env["maintenance.equipment.category"].create({"name": name, "technician_user_id": False}) for name in ("Vehicles", "Greenhouse", "Shop", "Tools")}
things = {}
for key, name, kind, place, model, who in [
    ("pump", "Irrigation pump", "Greenhouse", "Greenhouse 2, next to the door", "Two-inch centrifugal pump", None),
    ("heater", "Greenhouse heater", "Greenhouse", "Greenhouse 1, back wall", "Gas unit heater", None),
    ("tractor", "Compact tractor", "Vehicles", "Machine shed", "25 horsepower, with loader", None),
    ("van", "Delivery van", "Vehicles", "Parking lot", "High roof, 2021", "Theo"),
    ("potting", "Potting machine", "Tools", "Potting shed", "600 pots an hour", "Priya"),
    ("cooler", "Walk-in cooler", "Shop", "Behind the shop", "For cut flowers, 8 by 10 feet", None),
    ("register", "Cash register", "Shop", "Shop, front counter", "Touch screen with card reader", "Lena"),
    ("cart", "Nursery cart", "Tools", "Outside, bay 4", "Flatbed, 800 pounds", None),
]:
    # Who uses it: with the Employees app an employee, without it a user.
    if "employee_id" in env["maintenance.equipment"]._fields:
        used_by = {"equipment_assign_to": "employee", "employee_id": people[who].employee_id.id} if who else {"equipment_assign_to": "other"}
    else:
        used_by = {"owner_user_id": who and people[who].id}
    things[key] = env["maintenance.equipment"].create({
        "name": name, "category_id": kinds[kind].id, "place": place, "model": model, "maintenance_team_id": team.id, "photo": photo(key), **used_by,
    })


# ---- what was reported, and what comes again -----------------------------------------------------------------------------------------------
def report(who, what, thing, when, about="", has_it=None, planned=None, done=None, state="done"):
    """As if this person had reported it at that moment. Nobody gets a message about it now."""
    request = env["maintenance.request"].with_context(easy_repairs_quiet=True).create({
        "name": what, "equipment_id": things[thing].id if thing else False, "about": about, "maintenance_team_id": team.id,
        "reporter_id": people[who].id, "told_ids": [(6, 0, people["Owen"].ids)], "user_ids": [(6, 0, people[has_it].ids if has_it else [])],
        "schedule_date": planned, "schedule_end": planned and planned + timedelta(hours=1),
        "stage_id": env.ref("maintenance.stage_1" if has_it else "maintenance.stage_0").id,
        **({"employee_id": people[who].employee_id.id} if "employee_id" in env["maintenance.request"]._fields else {}),
    })
    if done is not None:
        request.with_context(easy_repairs_quiet=True).write({"state": state})
        request.close_date = (datetime.now(ZONE) - timedelta(days=done)).date()
        request.told_ids |= people[who]
    env.flush_all()
    env.cr.execute("UPDATE maintenance_request SET create_date = %s WHERE id = %s", [when, request.id])
    env.invalidate_all()
    return request


report("Theo", "Side door doesn't lock any more", "van", ago(days=1, hours=2), has_it="Owen", planned=on_day(0, 14))
report("Priya", "Left wheel is flat", "cart", ago(hours=5))
report("Dana", "Light over bay 4 flickers", None, ago(days=2, hours=3), about="Lamp outside, bay 4")
report("Priya", "Belt squeaks when it starts", "potting", ago(days=4), has_it="Owen", planned=on_day(-1, 9))
report("Lena", "Receipt printer eats the paper", "register", ago(days=3), has_it="Owen", done=1)
report("Theo", "Seat belt is stuck", "tractor", ago(days=6), has_it="Owen", done=4)
report("Lena", "Cooler hums louder than before", "cooler", ago(days=5), done=3, state="cancelled")

for what, thing, every, unit, day, who in [
    ("Check the water filter", "pump", 1, "week", 0, "Owen"),
    ("Clean the burner and test the alarm", "heater", 1, "month", 3, None),
    ("Oil change", "tractor", 3, "month", 12, None),
    ("Tire pressure and lights", "van", 2, "week", 5, "Theo"),
    ("Read and write down the temperature", "cooler", 1, "day", 1, None),
]:
    start = on_day(day)
    env["maintenance.request"].with_context(easy_repairs_quiet=True).create({
        "name": what, "equipment_id": things[thing].id, "maintenance_type": "preventive", "recurring_maintenance": True, "maintenance_team_id": team.id,
        "repeat_interval": every, "repeat_unit": unit, "schedule_date": start, "schedule_end": start + timedelta(hours=1), "user_ids": [(6, 0, people[who].ids if who else [])],
    })

env.cr.commit()
print("Ready. Log in as admin (Alex Juniper, the owner). Owen Pryce repairs, Dana Whitlock is the manager, everybody can report.")
