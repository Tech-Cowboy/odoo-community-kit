"""Demo data for Easy Supplies: Juniper Lane Nursery, a made-up plant nursery that uses up soil, gloves and printer paper.

    docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/supplies.py

For an empty database with easy_supplies. It renames your company, so don't run it where you work."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo.addons.easy_supplies.models import notice
from odoo.tools import BinaryBytes, file_open

ZONE = ZoneInfo("America/Chicago")

if env["product.template"].search_count([("is_supply", "=", True)]) or env["res.users"].search_count([("login", "=", "dana@juniperlane.example")]):
    raise SystemExit("There is data in this database already. Please use a new one.")


def moment(days, hour=None, minute=0):
    """So many days ago, at this hour by the clock on the nursery's wall. Without an hour it is the same time as now, so that the page says
    the same whether somebody runs this in the morning or in the evening. The database keeps UTC."""
    now = datetime.now(ZONE).replace(tzinfo=None, microsecond=0)
    then = datetime.combine(now.date(), now.time() if hour is None else time(hour, minute)) - timedelta(days=days)
    return then.replace(tzinfo=ZONE).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


def at(when, moves, who):
    """This person did it, and it was then. Odoo writes the present moment on everything that is done, and here it has to be in the past."""
    env.flush_all()
    if moves:
        env.cr.execute(
            "UPDATE stock_move_line SET date = %s, create_date = %s, write_uid = %s WHERE move_id IN %s", [when, when, people[who].id, tuple(moves.ids)])
        env.cr.execute("UPDATE stock_move SET date = %s, create_date = %s WHERE id IN %s", [when, when, tuple(moves.ids)])
    env.invalidate_all()


def newest(product):
    return env["stock.move"].search([("product_id", "=", product.id), ("state", "=", "done")], order="id desc", limit=1)


# ---- the company and its people --------------------------------------------------------------------------------------------------------
env.company.write({"name": "Juniper Lane Nursery", "phone": "(555) 555-0100", "email": "hello@juniperlane.example"})
if "tz" in env.company._fields:
    env.company.tz = "America/Chicago"
env["stock.warehouse"].search([("company_id", "=", env.company.id)], limit=1).name = "Juniper Lane"
env.ref("base.user_admin").write({"name": "Alex Juniper", "email": "alex@juniperlane.example", "tz": "America/Chicago", "notification_type": "inbox"})
buyers = env.ref("easy_supplies.group_buyer")
env.ref("base.user_admin").group_ids -= buyers  # Dana orders here, so she gets the messages
people = {"Alex": env.ref("base.user_admin")}
for name in ("Dana Whitlock", "Owen Pryce", "Lena Marsh", "Theo Banks", "Priya Nand"):
    first = name.split()[0]
    # The role Light is enough for everything on our page. They get the role User, so that the rest of Odoo looks the way most people know it.
    rights = env.ref("base.group_user") | env.ref("base.group_user_regular") | (buyers if first == "Dana" else env["res.groups"])
    # Without a password nobody can log in as them. Messages come into Odoo here, not by email.
    people[first] = env["res.users"].with_context(no_reset_password=True).create({
        "name": name, "login": f"{first.lower()}@juniperlane.example", "email": f"{first.lower()}@juniperlane.example",
        "tz": "America/Chicago", "notification_type": "inbox", "group_ids": rights.ids,
    })

if "odoobot_state" in env["res.users"]._fields:
    env["res.users"].search([]).odoobot_state = "disabled"  # no welcome chat in front of everything

# ---- places, units, kinds and stores ------------------------------------------------------------------------------------------------------
new_place = env["stock.location"].with_context(default_is_supply_place=True, default_usage="internal")
env.ref("base.group_user")._apply_group(env.ref("uom.group_uom"))  # "Units of Measure" in Odoo's settings: now a purchase order says "Case of 10" as well
places = {name: new_place.create({"name": name}) for name in ("Potting shed", "Shop counter", "Office", "Break room")}
units = {name: env["uom.uom"].create({"name": name}) for name in ("Bag", "Box", "Roll", "Ream", "Bucket", "Bottle", "Jar", "Pack")}
units["Case of 10"] = env["uom.uom"].create({"name": "Case of 10", "relative_factor": 10, "relative_uom_id": units["Box"].id})
kinds = {name: env["product.category"].create({"name": name}) for name in ("Growing", "Shop and office", "Cleaning")}
stores = {name: env["res.partner"].with_company(env.company).create({
    "name": name, "is_company": True, "supplier_rank": 1, "phone": phone, "email": email, "supply_every": every, "supply_lead": lead,
}) for name, phone, email, every, lead in [
    ("Fieldstone Growers Supply", "(555) 555-0141", "orders@fieldstone.example", 14, 3),
    ("Main Street Office", "(555) 555-0152", "hello@mainstreetoffice.example", 21, 2),
    ("Corner Hardware", "(555) 555-0163", "shop@cornerhardware.example", 14, 1),
]}

# ---- what gets used up ---------------------------------------------------------------------------------------------------------------------
supplies = {}
for key, name, kind, unit, place, store, price, sold_as, guess in [
    ("soil", "Potting soil", "Growing", "Bag", "Potting shed", "Fieldstone Growers Supply", 14.5, None, 0),
    ("fertilizer", "Slow-release fertilizer", "Growing", "Bucket", "Potting shed", "Fieldstone Growers Supply", 48, None, 0),
    ("trays", "Seedling trays", "Growing", "Pack", "Potting shed", "Fieldstone Growers Supply", 22, None, 0),
    ("rooting", "Rooting powder", "Growing", "Jar", "Potting shed", "Fieldstone Growers Supply", 9.75, None, 60),
    ("labels", "Plant labels", "Growing", "Pack", "Potting shed", "Fieldstone Growers Supply", 11, None, 0),
    ("twine", "Garden twine", "Growing", "Roll", "Potting shed", "Corner Hardware", 6.5, None, 0),
    ("gloves", "Nitrile gloves", "Growing", "Box", "Potting shed", "Fieldstone Growers Supply", 89, "Case of 10", 0),
    ("masks", "Dust masks", "Growing", "Box", "Potting shed", "Corner Hardware", 12, None, 30),
    ("receipt", "Receipt rolls", "Shop and office", "Roll", "Shop counter", "Main Street Office", 2.4, None, 0),
    ("paper", "Printer paper", "Shop and office", "Ream", "Office", "Main Street Office", 7.25, None, 0),
    ("trash", "Trash bags", "Cleaning", "Roll", "Break room", "Corner Hardware", 8.9, None, 0),
    ("soap", "Hand soap", "Cleaning", "Bottle", "Break room", "Corner Hardware", 4.25, None, 0),
    ("towels", "Paper towels", "Cleaning", "Roll", "Break room", "Corner Hardware", 3.1, None, 0),
    ("coffee", "Coffee", "Shop and office", "Bag", "Break room", None, 0, None, 5),
]:
    with file_open(f"easy_supplies/static/demo/{key}.jpg", "rb") as picture:
        photo = BinaryBytes(picture.read())
    supplies[key] = env["product.product"].create({
        "name": name, "is_supply": True, "is_storable": True, "type": "consu", "sale_ok": False, "categ_id": kinds[kind].id, "uom_id": units[unit].id,
        "supply_place_id": places[place].id, "supply_days": guess, "image_1920": photo, "standard_price": 0,
        "seller_ids": [(0, 0, {
            "partner_id": stores[store].id, "price": price, "uom_id": units[sold_as or unit].id, "min_qty": 0, "delay": stores[store].supply_lead,
        })] if store else [],
    })


# ---- ten weeks of counting and buying ----------------------------------------------------------------------------------------------------------
def count(who, key, days, number):
    env["easy.supplies"].with_user(people[who]).supplies_count([{"supply": supplies[key].id, "count": number}])
    at(moment(days), newest(supplies[key]), who)


def bought(days, **amounts):
    """Dana ordered these three days before, and Theo took them in."""
    page = env["easy.supplies"].with_user(people["Dana"])
    rows = {row["id"]: row for row in page.supplies_page()["supplies"]}
    by_store = {}
    for key, number in amounts.items():
        row = rows[supplies[key].id]
        known = [one["line"] for one in row["coming"]]
        by_store.setdefault(row["buy"]["store"], []).append({"supply": row["id"], "quantity": number, "unit": row["buy"]["unit_id"], "known": known})
    for store, lines in by_store.items():
        order = env["purchase.order"].browse(page.supplies_order(store, lines)["id"])
        order.write({"date_order": moment(days + 3), "date_approve": moment(days + 3)})
        lines = [{"line": line.id, "came": line.product_qty, "expected": line.product_qty} for line in order.order_line]
        env["easy.supplies"].with_user(people["Theo"]).supplies_here(order.id, lines)
        at(moment(days), order.order_line.move_ids, "Theo")


# When, by whom, and how many there were. The first count of each is where it starts. What came is in between.
story = [
    (70, "count", "Owen", {"soil": 9, "fertilizer": 3, "trays": 8, "labels": 6, "twine": 4, "gloves": 7}),
    (69, "count", "Lena", {"receipt": 14, "paper": 6, "trash": 5, "soap": 6, "towels": 12}),
    (56, "count", "Owen", {"soil": 4, "fertilizer": 2, "trays": 6, "gloves": 5}),
    (53, "bought", "", {"soil": 10, "towels": 12}),
    (48, "count", "Lena", {"receipt": 9, "paper": 4.5, "trash": 4, "soap": 5, "towels": 17}),
    (42, "count", "Priya", {"soil": 9, "fertilizer": 1.5, "trays": 4, "labels": 5, "twine": 3, "gloves": 3}),
    (39, "bought", "", {"gloves": 1, "fertilizer": 2, "paper": 6}),
    (28, "count", "Owen", {"soil": 4, "fertilizer": 2.5, "trays": 2, "gloves": 11}),
    (26, "bought", "", {"soil": 10, "trays": 6, "receipt": 10}),
    (21, "count", "Lena", {"receipt": 12, "paper": 7.5, "trash": 2, "soap": 4, "towels": 7}),
    (13, "count", "Priya", {"soil": 8.5, "fertilizer": 2, "trays": 5.5, "labels": 3.5, "twine": 2, "gloves": 6.5}),
    (6, "count", "Lena", {"receipt": 9, "paper": 6, "soap": 3, "towels": 3}),
    (4, "count", "Owen", {"soil": 5, "fertilizer": 1.5, "trays": 2.5, "labels": 3, "twine": 1.5, "gloves": 2.5, "coffee": 2}),
    (2, "count", "Lena", {"trash": 0.5}),
]
for days, what, who, amounts in story:
    if what == "count":
        for key, left in amounts.items():
            count(who, key, days, left)
    else:
        bought(days, **amounts)

# ---- and today -----------------------------------------------------------------------------------------------------------------------------------
page = env["easy.supplies"]
hardware = [{"supply": supplies[key].id, "quantity": number, "unit": supplies[key].uom_id.id} for key, number in (("soap", 6), ("towels", 12))]
ordered = page.with_user(people["Dana"]).supplies_order(stores["Corner Hardware"].id, hardware, day=str(datetime.now(ZONE).date()))
order = env["purchase.order"].browse(ordered["id"])
order.write({"date_order": moment(1, 16), "date_approve": moment(1, 16)})

page.with_user(people["Priya"]).supplies_report(supplies["trash"].id, left=0, note="I took the last one for the greenhouse")
page.with_user(people["Lena"]).supplies_report(what="Hose clamps, two inches", note="For the hose behind the shop")
env.cr.execute("UPDATE easy_supply_report SET create_date = %s WHERE product_id IS NOT NULL", [moment(1, 17, 5)])
env.cr.execute("UPDATE easy_supply_report SET create_date = %s WHERE product_id IS NULL", [moment(1, 15)])

# The two messages to Dana about that came yesterday as well. And this is what the job of every hour does at seven in the morning: tell her what
# nobody said. Here it is the message of this morning whatever time it is now, or the one of yesterday if it isn't seven yet.
notifications = env["mail.notification"]
yesterday = notifications.search([]).mail_message_id
yesterday.date = moment(1, 17, 5)
notice.MORNING = 0
page._morning()
(notifications.search([]).mail_message_id - yesterday).date = moment(0 if datetime.now(ZONE).hour >= 7 else 1, 7)

# Everybody has read everything, also Odoo's welcome in the channel "General": so a number at the messages means that something is new.
notifications.search([]).is_read = True
for member in env["discuss.channel.member"].search([]):
    member._mark_as_read(max(member.channel_id.message_ids.ids, default=0))

env.cr.commit()
print("Ready. Log in as admin (Alex Juniper, the owner). Dana Whitlock orders, everybody else counts and says what runs low.")
