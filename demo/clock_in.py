"""A made-up garden center, Juniper Lane Nursery, to try the clock with. Only for an empty test database with clock_in_tablet.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/clock_in.py
"""
import io
import random
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

from odoo.tools import BinaryBytes

HERE = ZoneInfo("America/Chicago")
now, dice = datetime.now(UTC).replace(tzinfo=None, microsecond=0), random.Random(7)
assert not env["hr.attendance"].search_count([]), "This database already has clock-ins. Use an empty one."


def at(day, hour, minute=0):
    """What the clock on the wall says there, as the UTC that Odoo stores."""
    return datetime.combine(day, time(hour, minute), HERE).astimezone(UTC).replace(tzinfo=None)


def portrait(skin, hair, shirt, long, wall):
    """Nobody real: a head, some hair, two shoulders."""
    picture = Image.new("RGB", (512, 512), wall)
    draw = ImageDraw.Draw(picture)
    if long:
        draw.rounded_rectangle((146, 120, 366, 372), 90, fill=hair)
    draw.rounded_rectangle((76, 372, 436, 620), 120, fill=shirt)
    draw.rounded_rectangle((220, 300, 292, 408), 34, fill=skin)
    draw.ellipse((168, 128, 344, 340), fill=skin)
    draw.pieslice((160, 104, 352, 310), 180, 360, fill=hair)
    draw.rounded_rectangle((160, 190, 352 if long else 214, 222), 16, fill=hair)
    file = io.BytesIO()
    picture.save(file, "PNG")
    return BinaryBytes(file.getvalue())


SKIN, HAIR = ("#f4d0b0", "#e3ab80", "#b97a50", "#8a5636"), ("#2f2622", "#6b432b", "#b0692f", "#dcb673", "#9a9793")
SHIRT, WALL = ("#155e6b", "#c8662f", "#5a7d45", "#7d4b73", "#c79a2b"), ("#f3ead7", "#dfe9e2", "#e8e0ea", "#f6dfcc")

company, boss = env.company, env.ref("base.user_admin")
company.name = "Juniper Lane Nursery"
boss.write({"name": "Alex Juniper", "tz": HERE.key})
env = env(context=dict(env.context, tz=HERE.key))
nursery = env["clock.place"].create({"name": "Juniper Lane Nursery", "point": "39.828, -98.579", "reach": 500, "tz": HERE.key})  # the middle of the United States

# Everybody with a login clocks in on their own phone. The seasonal helpers have none and use the tablet.
staff, helper, summer = {}, "Seasonal helper", date.today() - timedelta(days=170)
for number, (name, job, looks) in enumerate((  # looks: skin, hair, long hair
        ("Alex Juniper", "Owner", "040"), ("Dana Whitlock", "Nursery manager", "021"), ("Owen Pryce", "Greenhouse lead", "310"), ("Lena Marsh", "Cashier", "131"),
        ("Theo Banks", "Delivery driver", "220"), ("Priya Nand", "Plant care", "201"), ("Olivia Stone", helper, "331"), ("Omar Haddad", helper, "200"),
        ("Hannah Cole", helper, "011"), ("Marcus Webb", helper, "300"), ("Grace Kimura", helper, "101"), ("Samuel Ortiz", helper, "110"),
        ("Ruth Adler", helper, "041"), ("Peter Walsh", helper, "030"), ("Nina Petrova", helper, "111"), ("Caleb Hunt", helper, "020"))):
    first, login = name.split()[0], name.split()[0].lower() + "@juniperlane.example"
    user = boss if first == "Alex" else env["res.users"]
    if job not in ("Owner", helper):
        rights = [env.ref("base.group_user").id, env.ref("hr_attendance.group_hr_attendance_own").id]
        if first == "Dana":
            rights += [env.ref("hr_attendance.group_hr_attendance_manager").id, env.ref("hr.group_hr_user").id]
        user = user.with_context(no_reset_password=True).create({"name": name, "login": login, "email": login, "tz": HERE.key, "group_ids": [(6, 0, rights)]})
    staff[first] = env["hr.employee"].create({
        "name": name, "job_title": job, "user_id": user.id, "work_email": login if user else False, "tz": HERE.key, "clock_anywhere": first == "Theo",
        "contract_date_start": summer, "date_version": summer, "pin": "2468" if first == "Grace" else False,
        "image_1920": portrait(SKIN[int(looks[0])], HAIR[int(looks[1])], SHIRT[number * 2 % 5], looks[2] == "1", WALL[number % 4])})
if "odoobot_state" in env["res.users"]._fields:
    env["res.users"].search([]).odoobot_state = "disabled"  # no welcome chat in front of everything
for first in staff.keys() - {"Alex", "Dana"}:
    staff[first].write({"parent_id": staff["Dana"].id, "attendance_manager_id": staff["Dana"].user_id.id})


def clocked(first, come, go):
    """What the clock would have written down. The driver may clock in anywhere, the helpers use the tablet."""
    phone, place = bool(staff[first].user_id), {} if first == "Theo" else {"place_id": nursery.id, "meters": dice.randint(6, 90) if staff[first].user_id else 0}
    values = {"mode": "systray" if phone else "kiosk", "where": "anywhere" if first == "Theo" else "here", **place}
    return {"employee_id": staff[first].id, "check_in": come, "check_out": go, **{f"in_{name}": value for name, value in values.items()},
            **({f"out_{name}": value for name, value in values.items()} if go else {})}


hours, today = [], datetime.now(HERE).date()
yesterday = today - timedelta(days=1)
for back in range(12, 0, -1):
    day = today - timedelta(days=back)
    for first in staff if day.weekday() < 6 else ():
        if first != "Alex" and (dice.random() < .85 or first == "Priya" and day == yesterday):
            come = at(day, 8 if first in ("Lena", "Hannah") else 7, dice.randint(40, 59))
            forgot = first == "Priya" and day == yesterday  # her clock is still running, for "Forgot the clock?"
            hours.append(clocked(first, come, None if forgot else come + timedelta(hours=7, minutes=dice.randint(25, 58))))
if not any(entry["check_out"] is None for entry in hours):  # yesterday was a Sunday
    hours.append(clocked("Priya", at(yesterday, 7, 56), None))
for first, minutes in (("Dana", 141), ("Olivia", 97), ("Marcus", 94), ("Grace", 88), ("Caleb", 63)):
    hours.append(clocked(first, now - timedelta(minutes=minutes), None))
env["hr.attendance"].create(sorted(hours, key=lambda entry: entry["check_in"]))

env.cr.commit()
print("Ready. Attendances > Configuration > Workplaces has the nursery. Priya forgot to clock out yesterday, five people are in now, and Grace has the PIN 2468.")
