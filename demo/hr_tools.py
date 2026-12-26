"""A made-up garden center, Juniper Lane Nursery, with reviews, papers to sign and expenses. Only for an empty test database.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/hr_tools.py
"""
import base64
import io
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen.canvas import Canvas

today = datetime.now(ZoneInfo("America/Chicago")).date()


def day(ahead):
    return today + timedelta(days=ahead)


assert not env["hr.employee"].search_count([("active", "in", (True, False))]), "This database already has employees. Use an empty one."
company, boss = env.company, env.ref("base.user_admin")
company.write({"name": "Juniper Lane Nursery", "cost_rate": 0.4})  # a made-up rate, not the official one
boss.write({"name": "Alex Juniper", "email": "alex@juniperlane.example", "tz": "America/Chicago", "notification_type": "inbox"})
users, people = {"Alex": boss}, {"Alex": env["hr.employee"].create({"name": boss.name, "job_title": "Owner", "user_id": boss.id})}
for name, job in (("Dana Whitlock", "Nursery manager"), ("Owen Pryce", "Greenhouse lead"), ("Lena Marsh", "Cashier"),
                  ("Theo Banks", "Delivery driver"), ("Priya Nand", "Plant care")):
    first, login = name.split()[0], name.split()[0].lower() + "@juniperlane.example"
    group = env.ref("hr.group_hr_user" if first == "Dana" else "base.group_user")  # Dana looks after the people, the others only see their own
    users[first] = env["res.users"].with_context(no_reset_password=True).create(
        {"name": name, "login": login, "email": login, "tz": "America/Chicago", "notification_type": "inbox", "group_ids": [(6, 0, group.ids)]})
    people[first] = env["hr.employee"].create({"name": name, "job_title": job, "user_id": users[first].id, "work_email": login})


if "odoobot_state" in env["res.users"]:
    env["res.users"].search([]).odoobot_state = "disabled"  # no chat with the bot in the message counter


def by(who, records):  # what somebody does goes through the same buttons and rights as on the screen
    return records.with_user(users[who]).with_context(allowed_company_ids=company.ids)


# ------------------------------------------------------------ reviews
def talk(who, manager, ahead, answers=(), well="", work_on="", private="", goals=(), done=False):
    review = by(manager, env["staff.review"]).create({
        "employee_id": people[who].id, "date": day(ahead), "reviewer_id": users[manager].id, "goes_well": well, "work_on": work_on, "private_note": private,
        "goal_ids": [(0, 0, {"name": name, "due": day(due), "reached": reached}) for name, due, reached in goals]})
    if answers is None:
        return
    review.action_ask()
    review.sudo().reminded_on = day(-2)
    if answers:
        by(who, review).write(dict(zip(("answer_1", "answer_2", "answer_3"), answers)))
        by(who, review).action_send()
    if done:
        review.action_done()


talk("Owen", "Dana", -182, ("The tomato seedlings. We lost almost none this year.", "How the new irrigation computer works.", "The north door sticks, so we carry everything around."),
     "Calm and careful. The greenhouse has never looked better, and people like to ask Owen when they aren't sure.",
     "Say it earlier when something breaks, so that we can order the part in time.", "Could lead the whole greenhouse team from spring on.",
     (("Learn the irrigation computer", -40, True), ("Write down the watering times for the weekend crew", -3, False), ("Show Priya the seeding plan", 6, False)), True)
talk("Theo", "Dana", -170, ("Not one broken pot on the spring tour.", "Planning the route myself.", ""), "Reliable, and customers ask for him by name.", "Fill in the van log every day.",
     "", (("Van log without gaps for three months", -20, True),), True)
talk("Priya", "Dana", -155, ("The care cards for the houseplants.", "A course on plant diseases.", "Too many phone calls while I water."), "Knows every plant, and explains it well.",
     "Ask for help earlier in busy weeks.", "", (("Finish the course on plant diseases", 45, False),), True)
talk("Lena", "Dana", 2, ("The new gift card shelf. It paid for itself in a month.", "Ordering, and how we decide what to buy.", "The second register is slow on Saturdays."),
     "Quick and friendly, also when the line is long.")
talk("Theo", "Dana", 5)
talk("Dana", "Alex", 9)
talk("Priya", "Dana", 14, None)


# ------------------------------------------------------------ papers
def signed(paper, who, ahead, hour):
    env["staff.paper.sign"].create({
        "paper_id": paper.id, "employee_id": people[who].id, "state": "signed", "signed_name": people[who].name, "signed_by_id": users[who].id,
        "signed_on": datetime.combine(day(ahead), time(hour)) + timedelta(hours=6), "fingerprint": paper.fingerprint})


def pdf(title, lines):
    out = io.BytesIO()
    page = Canvas(out, pagesize=(400, 500), invariant=1)  # a small page can be read on a phone without zooming
    page.setTitle(title)
    page.setFont("Helvetica", 11)
    page.drawString(36, 456, "Juniper Lane Nursery")
    page.setFont("Helvetica-Bold", 22)
    page.drawString(36, 418, title)
    page.setFont("Helvetica", 13.5)
    for number, line in enumerate(lines):
        page.drawString(36, 376 - 30 * number, f"{number + 1}.  {line}")
    page.save()
    return {"filename": f"{title}.pdf", "content": base64.b64encode(out.getvalue()).decode()}


RULES = """<p>The greenhouse is warm, wet and full of cables. These rules keep everybody safe.</p>
<ul><li>Wear shoes that are closed and don't slip.</li><li>Roll up the hoses after watering. Nobody should trip over them.</li>
<li>Only Owen and Dana open the electric cabinet.</li><li>Drink enough. Above 90 degrees, take a break every hour.</li>%s</ul>
<p>If something is broken or feels wrong, stop and tell Owen.</p>"""
papers = by("Dana", env["staff.paper"])
handbook = papers.create({"name": "Staff handbook", "file": pdf("Staff handbook", (
    "We are open Monday to Saturday, from 8 to 6.", "If you are sick, call before 7:30: 555-0140.", "Ask for time off two weeks ahead.",
    "Breaks are 30 minutes, and they are yours.", "Plants with a red tag are for you at half price."))})
for number, who in enumerate(people):
    signed(handbook, who, -90 + number // 2, 9 + number)
van = papers.create({"name": "Driving the delivery van", "who": "some", "employee_ids": [(6, 0, [people[who].id for who in ("Theo", "Owen", "Dana")])], "file": pdf(
    "Driving the delivery van", ("Walk around the van before you start.", "Plants are strapped in, also for short trips.", "The phone stays in its holder while you drive.",
                                 "Write every trip in the van log.", "After an accident: stop, help, call Dana at 555-0141."))})
signed(van, "Theo", -31, 8)
signed(van, "Dana", -30, 16)
signed(van, "Owen", -28, 11)
old = papers.create({"name": "Working safely in the greenhouse", "body": RULES % ""})
for number, who in enumerate(people):
    signed(old, who, -200 + number, 10)
safety = papers.browse(old.action_new_version()["res_id"])
safety.body = RULES % "<li>New: the roof motor is switched off before anybody cleans the glass.</li>"
signed(safety, "Dana", -2, 9)
signed(safety, "Lena", -1, 12)
signed(safety, "Priya", -1, 15)
safety.action_ask()
safety.sudo().sign_ids.filtered(lambda sign: sign.state == "open").reminded_on = day(-2)  # they can be reminded today


# ------------------------------------------------------------ expenses
def receipt(shop, *lines):
    """Drawn, so that nobody's real receipt is in here."""
    page = Image.new("RGB", (480, 660), "#f8f6f0")
    pen, big, small = ImageDraw.Draw(page), ImageFont.load_default(38), ImageFont.load_default(25)
    pen.text((240, 70), shop, "#2b2b2b", ImageFont.load_default(34), "mm")
    pen.text((240, 620), "Thank you!", "#555555", small, "mm")
    end = 170 + 50 * len(lines)
    for number, (name, price) in enumerate([*lines, ("Total", sum(price for _, price in lines))]):
        y, font = (end + 50, big) if number == len(lines) else (170 + 50 * number, small)
        pen.text((40, y), name, "#2b2b2b", font, "lm")
        pen.text((440, y), f"{price:.2f}", "#2b2b2b", font, "rm")
    for y in (120, end):
        pen.line((40, y, 440, y), "#555555", 2)
    table = Image.new("RGB", (640, 800), "#7b5a3e")
    pen = ImageDraw.Draw(table)
    for y in range(0, 800, 200):
        pen.line((0, y, 640, y), "#5c4029", 4)
    paper = page.convert("RGBA").rotate(3, expand=True, resample=Image.BICUBIC)
    table.paste(paper, (64, 56), paper)
    out = io.BytesIO()
    table.save(out, "JPEG", quality=85)
    return {"filename": "receipt.jpg", "content": base64.b64encode(out.getvalue()).decode()}


def spent(who, what, ahead, price=0.0, miles=0.0, picture=False, note="", until="asked", answer=""):
    cost = by(who, env["staff.cost"]).create({
        "name": what, "date": day(ahead), "kind": "drove" if miles else "bought", "price": price, "distance": miles, "receipt": picture, "note": note})
    cost.action_send()
    theirs = by("Alex" if who == "Dana" else "Dana", cost)
    if until == "declined":
        theirs.answer = answer
        theirs.action_decline()
    if until in ("approved", "paid"):
        theirs.action_approve()
    if until == "paid":
        theirs.action_paid()
        cost.sudo().write({"paid_on": day(ahead + 9)})


spent("Owen", "Hose clamps", -48, 17.6, picture=receipt("Maple Street Hardware", ("Hose clamps x 8", 17.6)), until="paid")
spent("Lena", "Ribbon for the gift cards", -41, 22.35, picture=receipt("The Paper Corner", ("Ribbon, green", 12.4), ("Ribbon, cream", 9.95)), until="paid")
spent("Theo", "Straps for the van", -6, 31.8, picture=receipt("Maple Street Hardware", ("Ratchet straps x 4", 31.8)), until="approved")
spent("Theo", "Parking at the farmers market", -5, 12, note="The machine gave no receipt", until="approved")
spent("Lena", "Stamps for the spring cards", -4, 24, picture=receipt("Lakeside Post Office", ("Stamps, sheet of 20 x 2", 24.0)), until="approved")
spent("Priya", "Gloves", -4, 18.75, picture=receipt("Maple Street Hardware", ("Work gloves x 3", 18.75)), until="declined", answer="Are these for the team or for home? Please write it in the note and send it again.")
spent("Theo", "Seedlings to the lake houses", -2, miles=38, note="The van was in the shop. Nursery to Lakeside and back")
spent("Dana", "Lunch with the glass supplier", -2, 46.2, picture=receipt("Cafe Birdsong", ("Lunch menu x 2", 39.0), ("Lemonade x 2", 7.2)))
spent("Priya", "Plant labels", -1, 27.5, picture=receipt("The Paper Corner", ("Plant labels, 500", 27.5)))

env["mail.notification"].search([]).write({"is_read": True})  # nothing unread to start with
for member in env["discuss.channel.member"].search([]):
    member._mark_as_read(env["mail.message"].search([], order="id desc", limit=1).id)
env.cr.commit()
print("Ready. Open Staff Desk: Dana looks after everybody, Owen, Lena, Theo and Priya see their own, and Alex is the admin.")
