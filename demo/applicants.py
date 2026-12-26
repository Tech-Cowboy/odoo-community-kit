"""A made-up garden center, Juniper Lane Nursery, that is hiring for spring. Only for a test database with bridge_applicants.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/applicants.py

If the Staff Bridge is connected already, run it after the staff list has arrived: people who are there get their login, and are not made twice.
"""
from datetime import date, timedelta
from io import BytesIO

from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas

LOGINS = "@juniperlane.example"
assert not env["res.users"].search_count([("login", "like", LOGINS)]), "Somebody of the nursery has a login already. Take an empty database."

today, boss = date.today(), env.ref("base.user_admin")
env.company.name = "Juniper Lane Nursery"
boss.write({"name": "Alex Juniper", "email": "alex" + LOGINS, "tz": "America/Chicago"})

# ---------------------------------------------------------------- who works here, and who may see applicants
officer = ["base.group_partner_manager", "hr.group_hr_user", "hr_recruitment.group_hr_recruitment_user"]  # Dana hires
people = {}
for name, job, phone, rights in (
        ("Alex Juniper", "Owner", "555-0101", []),
        ("Dana Whitlock", "Nursery manager", "555-0102", officer),
        ("Owen Pryce", "Greenhouse lead", "555-0103", ["hr_recruitment.group_hr_recruitment_interviewer"]),  # sees only those he interviews
        ("Lena Marsh", "Cashier", "555-0104", []),
        ("Theo Banks", "Delivery driver", "555-0105", []),
        ("Priya Nand", "Plant care", "555-0106", [])):
    email = name.split()[0].lower() + LOGINS
    person = env["hr.employee"].search([("work_email", "=", email)], limit=1)
    person = person or env["hr.employee"].create({"name": name, "job_title": job, "work_email": email, "work_phone": phone})
    if name == boss.name:
        person.user_id = boss
    else:
        person.user_id = env["res.users"].with_context(no_reset_password=True).create({
            "name": name, "login": email, "email": email, "phone": phone, "tz": "America/Chicago",
            "group_ids": [(6, 0, [env.ref(right).id for right in ["base.group_user", *rights]])]})
    people[name.split()[0]] = person

# ---------------------------------------------------------------- the jobs, and Dana looks after them
jobs = {}
for name, places in (("Plant Care Assistant", 2), ("Delivery Driver", 1), ("Cashier", 2)):
    jobs[name] = env["hr.job"].search([("name", "=", name)], limit=1) or env["hr.job"].create({"name": name})
    jobs[name].write({"no_of_recruitment": places, "recruiter_id": people["Dana"].id})
env["hr.applicant"].search([("recruiter_id", "=", False)]).recruiter_id = people["Dana"]


def resume(name, job, lines):
    file = BytesIO()
    page = Canvas(file, pagesize=(612, 792))
    page.setFillColor(HexColor("#155e6b"))
    page.rect(0, 690, 612, 102, stroke=0, fill=1)
    page.setFillColor(HexColor("#ffffff"))
    page.setFont("Helvetica-Bold", 30)
    page.drawString(54, 730, name)
    page.setFillColor(HexColor("#262626"))
    for number, line in enumerate([f"Applying for: {job}", "", *lines]):
        page.setFont("Helvetica-Bold" if number == 0 else "Helvetica", 14)
        page.drawString(54, 640 - 24 * number, line)
    page.save()
    return file.getvalue()


def apply(name, job, stage, stars, tags, note, *lines):
    applicant = env["hr.applicant"].create({
        "partner_name": name, "email_from": name.lower().replace(" ", ".") + "@mail.example", "job_id": jobs[job].id, "priority": str(stars),
        "stage_id": env["hr.recruitment.stage"].search([("name", "=", stage)], limit=1).id or False, "applicant_notes": note and f"<p>{note}</p>",
        "availability": today + timedelta(days=14), "categ_ids": [(6, 0, [
            (env["hr.applicant.category"].search([("name", "=", tag)], limit=1) or env["hr.applicant.category"].create({"name": tag})).id for tag in tags])]})
    applicant.message_main_attachment_id = env["ir.attachment"].create({
        "name": name.lower().replace(" ", "-") + ".pdf", "raw": resume(name, job, lines), "res_model": "hr.applicant", "res_id": applicant.id})
    return applicant


# ---------------------------------------------------------------- they left their papers at the counter, and Lena typed them in
env = env(context={**env.context, "just_moved": True})  # no “we received your application” to made-up people
rosa = apply("Rosa Delgado", "Cashier", "Qualification", 2, ["Weekends"], "Left her papers at the counter. Lena knows her from school.",
             "Bakery sales, Sweet Crumb, 2024 to 2026", "Counted the register every evening")
apply("Peter Holm", "Plant Care Assistant", "New", 0, [], "", "Retired teacher", "Thirty years of gardening at home")
rosa.interviewer_ids = people["Owen"].user_id
rosa.activity_schedule("mail.mail_activity_data_call", today, summary="Ask about Saturdays", user_id=people["Dana"].user_id.id)

# Without Enterprise on the other side, a few more, so that there is something to look at.
if not env["hr.applicant"].search_count([("bridge_from_there", "=", True)]):
    apply("Noor Haddad", "Plant Care Assistant", "First Interview", 2, ["Weekends"], "Friendly on the phone.",
          "Greenhouse helper, Fernside Growers, 2023 to 2026")
    apply("Hanna Lindqvist", "Plant Care Assistant", "Contract Proposal", 3, ["Full time"], "Two years with orchids.",
          "Orchid care, Glasshouse Nine, 2024 to 2026")
    apply("Samir Doshi", "Delivery Driver", "First Interview", 2, ["Own van"], "Clean driving record.", "Parcel driver, Quickstep Couriers, 2022 to 2026")
    apply("Grace Okafor", "Delivery Driver", "New", 0, [], "", "Moving helper and driver, Two Hands Moving, 2023 to 2026")
    apply("Ivy Tran", "Cashier", "Second Interview", 3, ["Weekends", "Speaks Spanish"], "Calm with a long line.", "Cashier, Harbor Grocery, 2023 to 2026")

env.cr.commit()
print("Ready. Open Recruitment > Applications > All Applications. Dana may see and hire everybody, Owen sees Rosa, whom he interviews.")
