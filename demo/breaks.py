"""A made-up garden center, Juniper Lane Nursery, in the middle of a working day: people are here, on a break, late and off.
Only for an empty test database with clock_breaks and here_today. All times are around the moment when you run it, by the clock in Chicago,
so it looks best between noon and seven in the evening over there. At any other time, change HERE to a place where it's early afternoon now.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/breaks.py
"""
import io
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

from odoo.tools import BinaryBytes

HERE = ZoneInfo("America/Chicago")
now = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
today = datetime.now(HERE).date()
assert not env["hr.attendance"].search_count([]), "This database already has clock-ins. Use an empty one."
assert "clock.breaks" in env and "here.today" in env, "Please install clock_breaks and here_today first."


def ago(minutes):
    return now - timedelta(minutes=minutes)


def at(day, clock):
    """What the clock on the wall says there, as the UTC that Odoo stores."""
    return datetime.combine(day, time.fromisoformat(clock), HERE).astimezone(UTC).replace(tzinfo=None)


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
company.write({"name": "Juniper Lane Nursery", "attendance_validation": "no_validation"})
boss.write({"name": "Alex Juniper", "email": "alex@juniperlane.example", "tz": HERE.key, "notification_type": "inbox"})
# The overtime rules of Odoo stay out of this: they would cut the made-up days into parts.
env = env(context=dict(env.context, tz=HERE.key, skip_time_rules=True, mail_auto_subscribe_no_notify=True))

# ------------------------------------------------------------ people
own, everything = env.ref("base.group_user") + env.ref("hr_attendance.group_hr_attendance_own"), env.ref("hr_attendance.group_hr_attendance_manager") + env.ref("hr.group_hr_user")
staff, helper = {}, "Seasonal helper"
for number, (name, job, looks) in enumerate((  # looks: skin, hair, long hair. The helpers have no login: they use the tablet at the wall
        ("Alex Juniper", "Owner", "040"), ("Dana Whitlock", "Nursery manager", "021"), ("Owen Pryce", "Greenhouse lead", "310"), ("Lena Marsh", "Cashier", "131"),
        ("Theo Banks", "Delivery driver", "220"), ("Priya Nand", "Plant care", "201"), ("Olivia Stone", helper, "301"), ("Omar Haddad", helper, "200"),
        ("Hannah Cole", helper, "011"), ("Marcus Webb", helper, "300"), ("Grace Kimura", helper, "101"), ("Samuel Ortiz", helper, "110"))):
    first, login = name.split()[0], name.split()[0].lower() + "@juniperlane.example"
    user = boss if first == "Alex" else env["res.users"]
    if job not in ("Owner", helper):
        user = env["res.users"].with_context(no_reset_password=True).create({
            "name": name, "login": login, "email": login, "tz": HERE.key, "notification_type": "inbox", "group_ids": [(6, 0, (own + everything if first == "Dana" else own).ids)]})
    skin, hair, long = map(int, looks)
    staff[first] = env["hr.employee"].create({
        "name": name, "job_title": job, "user_id": user.id, "work_email": login if job != helper else False, "mobile_phone": f"(312) 555-01{number + 20}", "tz": HERE.key,
        "contract_date_start": today - timedelta(days=170), "image_1920": portrait(SKIN[skin], HAIR[hair], SHIRT[number % 5], long, WALL[number % 4])})
if "odoobot_state" in env["res.users"]._fields:
    env["res.users"].search([]).odoobot_state = "disabled"  # no chat with the bot in the message counter
for member in env["discuss.channel.member"].search([]):
    member._mark_as_read(max(member.channel_id.message_ids.ids, default=0))  # nor Odoo's welcome in the channel "General"


# ------------------------------------------------------------ the two weeks before today
def worked(who, *times):
    """("08:00", "12:00") on the clock, and a break after it if there is more to come."""
    return [{"employee_id": staff[who].id, "check_in": start, "check_out": stop, "out_break": number < len(times)} for number, (start, stop) in enumerate(times, 1)]


hours, closed = [], ("12-25", "01-01")
before = [day for day in (today - timedelta(days=number) for number in range(1, 15)) if day.weekday() != 6 and f"{day:%m-%d}" not in closed]
for number, day in enumerate(before):
    for place, who in enumerate(("Dana", "Owen", "Lena", "Theo", "Priya", "Olivia", "Omar", "Hannah")):
        if (number + place) % 6 == 5:
            continue  # a day off
        came, minutes = at(day, ("07:30", "08:00", "09:00", "08:15", "08:00", "09:30", "10:00", "08:30")[place]) + timedelta(minutes=(number * 7 + place * 5) % 9 - 4), 30 + (number * 3 + place) % 7
        lunch = came + timedelta(hours=4, minutes=(number * 11 + place * 13) % 45)
        back = lunch + timedelta(minutes=minutes)
        left = back + timedelta(hours=3, minutes=40 + (number * 13 + place * 7) % 40)
        if (who, number) in (("Owen", 1), ("Olivia", 3), ("Owen", 8)):
            hours += worked(who, (came, came + timedelta(hours=6, minutes=20)))  # no break at all
        elif (who, number) in (("Lena", 2), ("Hannah", 9)):
            hours += worked(who, (came, lunch), (lunch + timedelta(minutes=18), left))  # too short
        elif (who, number) == ("Priya", 4):
            hours += worked(who, (came, lunch + timedelta(minutes=80)), (back + timedelta(minutes=80), left + timedelta(minutes=30)))  # too late
        elif (who, number) != ("Theo", 0):
            hours += worked(who, (came, lunch), (back, left))
hours.append({"employee_id": staff["Theo"].id, "check_in": at(before[0], "08:12"), "check_out": at(before[0], "12:06"), "out_break": True})  # and he never pressed "I'm back"

# ------------------------------------------------------------ today
for who, *times in (("Dana", 310, 101, 70), ("Owen", 276), ("Lena", 254, 12), ("Priya", 185), ("Olivia", 150), ("Omar", 130), ("Hannah", 395, 170, 138), ("Samuel", 490, 250, 218, 15)):
    moments = [*map(ago, times), *([False] if len(times) % 2 else [])]
    entries = worked(who, *zip(moments[::2], moments[1::2]))
    entries[-1]["out_break"] = who == "Lena"
    hours += entries
entries = env["hr.attendance"].create(sorted(hours, key=lambda entry: entry["check_in"]))
for number, entry in enumerate(entries.filtered(lambda one: one.check_out and one.check_out < ago(1000) and one.employee_id != staff["Theo"])):
    if number % 3 == 0:
        start = entry.check_in + timedelta(minutes=95)
        env["clock.rest"].create({"employee_id": entry.employee_id.id, "attendance_id": entry.id, "start": start, "stop": start + timedelta(minutes=9 + number % 4)})
env["clock.rest"].create({"employee_id": staff["Olivia"].id, "attendance_id": staff["Olivia"].last_attendance_id.id, "start": ago(4)})


# ------------------------------------------------------------ who should be here today
def quarter(minutes, ahead=False):
    """That long ago on the wall clock, on a quarter of an hour."""
    moment = ago(minutes).replace(second=0)
    return moment - timedelta(minutes=moment.minute % 15) + timedelta(minutes=15 if ahead else 0)


plans = {"Dana": (310, "Shop"), "Owen": (276, "Greenhouse"), "Lena": (254, "Register"), "Theo": (35, "Deliveries"), "Priya": (185, "Watering"), "Olivia": (150, "Potting"),
         "Omar": (130, "Yard"), "Hannah": (395, "Register"), "Marcus": (-75, "Closing"), "Samuel": (490, "Yard")}
for who, (minutes, job) in plans.items():
    start = quarter(minutes, minutes < 0)
    stop = start + timedelta(hours=8 if minutes > 0 else 4)
    if "week.schedule" in env:  # with the Week Schedule of this kit, the plan comes from there
        env[env["week.schedule"]._shift_model()].create({"name": job, "start": start, "stop": stop, "employee_ids": staff[who].ids, "company_id": company.id})
    first, last = (moment.replace(tzinfo=UTC).astimezone(HERE) for moment in (start, stop))
    line = {"hour_from": first.hour + first.minute / 60 if first.date() == today else 0, "hour_to": last.hour + last.minute / 60 if last.date() == today else 23.75}
    staff[who].resource_calendar_id = env["resource.calendar"].create({
        "name": f"{first:%-I:%M %p} to {last:%-I:%M %p}", "company_id": company.id, "attendance_ids": [(5, 0, 0)] + [(0, 0, {"dayofweek": str(day), **line}) for day in range(7)]})

# Alex comes and goes as he likes, so nobody expects him at a certain time.
staff["Alex"].resource_calendar_id = env["resource.calendar"].create({"name": "As he likes", "company_id": company.id, "calendar_type": "undefined"})

# Grace is off today, and that is approved. Entered with its answer, so that no messages go out.
kind = env["hr.work.entry.type"].search([("requires_allocation", "=", False), ("request_unit", "=", "day"), ("count_as", "=", "absence")], limit=1)
staff["Grace"].resource_calendar_id = staff["Dana"].resource_calendar_id
env["hr.leave"].with_context(leave_fast_create=True, leave_skip_state_check=True).create({
    "employee_id": staff["Grace"].id, "work_entry_type_id": kind.id, "request_date_from": today, "request_date_to": today, "state": "validate"})

env.cr.commit()
if not 12 <= datetime.now(HERE).hour < 19:
    print(f"It's {datetime.now(HERE):%-I:%M %p} at the nursery right now, so its times look a little odd. See the first lines of this file.")
print("Ready. Attendances > Breaks shows two weeks, and Theo didn't come back from a break. Here Today shows who is here now. Owen's meal break is due soon.")
