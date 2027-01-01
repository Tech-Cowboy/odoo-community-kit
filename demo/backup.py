"""A made-up garden center, Juniper Lane Nursery, with customers, orders, pictures and papers: something that would hurt to lose.
Only for an empty test database with nightly_backup, contacts and project.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/backup.py
"""
import io
import math
import random
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw
from reportlab.pdfgen.canvas import Canvas

ZONE = ZoneInfo("America/Chicago")
random.seed(25)  # the same nursery every time


def on_day(days, hour=16):
    """A day from today, at this hour by the clock on the nursery's wall. The database keeps world time."""
    day = datetime.now(ZONE).date() + timedelta(days=days)
    return datetime.combine(day, time(hour), ZONE).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


assert not env["project.project"].search_count([]) and not env["res.users"].search_count([("login", "=", "owen@juniperlane.example")]), \
    "There is data in this database already. Use an empty one."

# ------------------------------------------------------------ the company and its people
company, boss = env.company, env.ref("base.user_admin")
company.write({"name": "Juniper Lane Nursery", "email": "hello@juniperlane.example", "phone": "(555) 555-0100"})
boss.write({"name": "Alex Juniper", "email": "alex@juniperlane.example", "tz": "America/Chicago", "notification_type": "inbox"})
users = {"Alex": boss}
for name in ("Dana Whitlock", "Owen Pryce", "Lena Marsh", "Theo Banks", "Priya Nand"):
    first = name.split()[0]
    login = f"{first.lower()}@juniperlane.example"
    users[first] = env["res.users"].with_context(no_reset_password=True).create({
        "name": name, "login": login, "email": login, "tz": "America/Chicago", "notification_type": "inbox",
        "group_ids": [(6, 0, env.ref("project.group_project_user").ids)]})
if "odoobot_state" in env["res.users"]:
    env["res.users"].search([]).odoobot_state = "disabled"  # no chat with the bot in the message counter

# ------------------------------------------------------------ customers
customers = {}
for number, (name, person, street, city) in enumerate([
    ("Harbor Street Inn", "Marta Quinn", "12 Harbor Street", "Lakeview"), ("Cedar Lane School", "Tom Okafor", "300 Cedar Lane", "Millbrook"),
    ("The Copper Kettle", "Ines Duarte", "48 Market Square", "Lakeview"), ("Brightwater Clinic", "Dr. Paul Heller", "7 Brightwater Road", "Eastfield"),
    ("Finch & Daughter Florists", "Rosa Finch", "91 Orchard Avenue", "Millbrook"), ("Maple Court Apartments", "Gwen Abbott", "1500 Maple Court", "Eastfield"),
    ("Riverside Library", "Samir Patel", "22 Riverside Drive", "Lakeview"), ("Oak & Ivy Weddings", "Clara Jensen", "5 Mill Lane", "Millbrook"),
], 10):
    customers[name] = env["res.partner"].create({
        "name": name, "is_company": True, "street": street, "city": city, "phone": f"(555) 555-01{number}",
        "email": f"office@{''.join(letter for letter in name.lower() if letter.isalpha())}.example",
        "child_ids": [(0, 0, {"name": person, "phone": f"(555) 555-01{number + 20}"})]})
for number, name in enumerate(
        ["Nora Lindqvist", "Ben Alvarado", "Yuki Tanaka", "Harold Pierce", "Amara Diallo", "Jonas Weber", "Tessa Romano", "Eli Whitcomb"], 50):
    customers[name] = env["res.partner"].create({"name": name, "phone": f"(555) 555-01{number}", "email": f"{name.split()[0].lower()}@mail.example",
                                                 "comment": "Likes to be called before we deliver." if number % 3 == 0 else False})


# ------------------------------------------------------------ pictures, drawn here, so that nobody has to ask whose they are
def leaf(draw, x, y, angle, length, width, color):
    side = [(math.cos(angle) * length * along - math.sin(angle) * width * math.sin(math.pi * along) * turn,
             math.sin(angle) * length * along + math.cos(angle) * width * math.sin(math.pi * along) * turn)
            for turn, steps in ((1, range(11)), (-1, range(10, -1, -1))) for along in (step / 10 for step in steps)]
    draw.polygon([(x + dx, y + dy) for dx, dy in side], fill=color)


def plant(kind, back, pot="#b5623c", bloom="#c8323a"):
    """A plant in its pot, 1280 by 720, as PNG."""
    image = Image.new("RGB", (1280, 720), back)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 560, 1280, 720), fill="#e9dcc7")
    for middle in {"row": (260, 640, 1020), "firs": (260, 640, 1020), "pair": (430, 850)}.get(kind, (640,)):
        small = 0.72 if kind in ("row", "firs", "pair") else 1
        greens = ("#2f6b45", "#3f8557", "#5a9e6c")
        if kind in ("tree", "pair"):
            draw.rectangle((middle - 9, 230, middle + 9, 470), fill="#7a5236")
            for ball in range(26):
                x, y = middle + random.randint(-120, 120) * small, 210 + random.randint(-110, 90) * small
                draw.ellipse((x - 48, y - 48, x + 48, y + 48), fill=greens[ball % 3])
            for _fruit in range(9):
                x, y = middle + random.randint(-120, 120) * small, 215 + random.randint(-110, 90) * small
                draw.ellipse((x - 17, y - 14, x + 17, y + 14), fill=bloom)
        elif kind == "firs":
            for floor, wide in enumerate((60, 85, 110)):
                top = 170 + floor * 75
                draw.polygon([(middle, top), (middle + wide, top + 125), (middle - wide, top + 125)], fill=greens[floor])
        else:
            for number in range(22):
                leaf(draw, middle, 450, math.radians(-170 + number * 160 / 21), random.randint(190, 300) * small, 30 * small, greens[number % 3])
            if kind != "fern":
                for _flower in range(6):
                    x, y = middle + random.randint(-150, 150) * small, 250 + random.randint(-60, 80)
                    for petal in range(7):
                        leaf(draw, x, y, petal * math.tau / 7, 62 * small, 17 * small, bloom)
                    draw.ellipse((x - 11, y - 11, x + 11, y + 11), fill="#f2c14e")
        wide = 125 * small
        draw.polygon([(middle - wide, 450), (middle + wide, 450), (middle + wide * .72, 640), (middle - wide * .72, 640)], fill=pot)
        draw.rounded_rectangle((middle - wide * 1.12, 430, middle + wide * 1.12, 480), 8, fill=pot, outline="#00000022")
    file = io.BytesIO()
    image.save(file, "PNG")
    return file.getvalue()


def paper(number, customer, lines):
    """An order on one page."""
    file = io.BytesIO()
    page = Canvas(file, pagesize=(595, 842))
    page.setFont("Helvetica-Bold", 20)
    page.drawString(56, 770, "Juniper Lane Nursery")
    page.setFont("Helvetica", 12)
    for row, text in enumerate([f"Order {number}", customer.name, customer.street or "", customer.city or "", "", *lines]):
        page.drawString(56, 730 - row * 20, text)
    page.save()
    return file.getvalue()


# ------------------------------------------------------------ the board with the winter orders
stages = env["project.task.type"].create([{"name": name, "sequence": number, "fold": name == "Delivered"} for number, name in enumerate(
    ("Ordered", "In the greenhouse", "Ready to go", "On the truck", "Delivered"), 1)])
project = env["project.project"].create({"name": "Winter orders", "user_id": users["Dana"].id, "type_ids": [(6, 0, stages.ids)]})
tags = {name: env["project.tags"].create({"name": name, "color": color})
        for name, color in (("Delivery", 4), ("Pickup", 10), ("Fragile", 1), ("Plant care", 3))}
number = 1041
for stage, name, customer, who, due, tag, picture, notes in [
    (0, "Seed list for spring", "Finch & Daughter Florists", "Dana", 12, "Pickup", None, [("Dana", "Rosa sends us her wishes by the end of the week.")]),
    (0, "24 pots of lavender for the terrace", "The Copper Kettle", "Priya", 9, "Delivery", ("row", "#ece6f2", "#8a6f5c", "#7d5ba6"), []),
    (0, "Two olive trees for the entrance", "Brightwater Clinic", "Owen", 14, "Fragile", ("pair", "#dfeaea", "#4d6b73", "#5b4a7a"),
     [("Owen", "They have to stay above freezing on the way. I ask Theo for the covered truck.")]),
    (1, "40 poinsettias for the lobby", "Harbor Street Inn", "Owen", 3, "Delivery", ("bloom", "#f3e3da", "#b5623c", "#c8323a"),
     [("Lena", "Marta called: eight of them in white, please."), ("Owen", "Done. They stand at the back of house 2.")]),
    (1, "Centerpieces for twelve tables", "Oak & Ivy Weddings", "Priya", 6, "Fragile", ("row", "#f6ecd9", "#d6c7ae", "#e07a8b"),
     [("Priya", "First one is ready. The photo is attached.")]),
    (1, "Ferns for the reading room", "Riverside Library", "Priya", 8, "Plant care", ("fern", "#e2ecdf", "#c58b4b", "#000000"), []),
    (2, "Lemon tree, repotted", "Nora Lindqvist", "Lena", 1, "Pickup", ("tree", "#fbf1d3", "#3f6f7a", "#f2c14e"),
     [("Lena", "She comes on her way home, after five.")]),
    (2, "Wreath and six amaryllis", "Harold Pierce", "Lena", 1, "Pickup", ("bloom", "#efe1e1", "#6d7f5b", "#d9483b"), []),
    (3, "30 small firs for the courtyard", "Maple Court Apartments", "Theo", 0, "Delivery", ("firs", "#dde7ee", "#7a5236"),
     [("Theo", "Gate on the left side. Gwen has the key.")]),
    (3, "Planters for the front door", "Cedar Lane School", "Theo", 0, "Delivery", ("bloom", "#e6ead6", "#4d5d73", "#e7a45f"), []),
    (4, "Christmas cactus, 15 pieces", "Finch & Daughter Florists", "Theo", -2, "Delivery", None, []),
    (4, "Winter care for the lobby plants", "Harbor Street Inn", "Priya", -4, "Plant care", None,
     [("Priya", "Everything watered and trimmed. Next time in six weeks.")]),
]:
    number += 1
    lines = [f"{name}", f"To be ready on {on_day(due).date():%B %-d, %Y}"]
    task = env["project.task"].create({
        "name": name, "project_id": project.id, "stage_id": stages[stage].id, "partner_id": customers[customer].id, "user_ids": [(6, 0, users[who].ids)],
        "date_deadline": on_day(due), "tag_ids": [(6, 0, tags[tag].ids)], "description": f"<p>Order {number} for {customers[customer].name}.</p>"})
    env["ir.attachment"].create({
        "name": f"Order {number}.pdf", "raw": paper(number, customers[customer], lines), "res_model": "project.task", "res_id": task.id})
    if picture:
        task.displayed_image_id = env["ir.attachment"].create(
            {"name": f"{name}.png", "raw": plant(*picture), "res_model": "project.task", "res_id": task.id})
    for author, text in notes:
        task.with_user(users[author]).message_post(body=text, message_type="comment", subtype_xmlid="mail.mt_comment")

# Odoo welcomes everybody in the channel "General". All of that is read, so that no green number stands next to the messages.
for member in env["discuss.channel.member"].search([]):
    member._mark_as_read(max(member.channel_id.message_ids.ids, default=0))

env.cr.commit()
print(f"Ready. {len(customers)} customers and {project.task_count} orders with pictures and papers. Look at Project > Winter orders, and at Nightly Backup.")
