"""A made-up garden center, Juniper Lane Nursery, to try your brand with. Only for an empty test database that has Contacts.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/white_label.py

The brand itself isn't set up here: that's what you want to try. A logo, an icon and a picture to upload are in demo/white_label.
"""
from datetime import timedelta

from markupsafe import Markup

from odoo import fields

assert not env["res.partner"].search_count([("email", "=like", "%.example")]), "This database already has data. Use an empty one."
now = fields.Datetime.now()

# The company. Its own logo, for invoices, is under Settings > Users & Companies > Companies.
company = env.company
company.write({
    "name": "Juniper Lane Nursery", "street": "12 Orchard Road", "city": "Juniper", "phone": "+1 555-0100",
    "email": "hello@juniperlane.example", "website": "https://juniperlane.example",
})

# The team. Nobody gets a password here: set one under Settings > Users, if you want to log in as somebody else.
boss = env.ref("base.user_admin")
boss.write({"name": "Alex Juniper", "email": "alex@juniperlane.example", "phone": "+1 555-0101", "tz": "America/Chicago",
            "signature": Markup("<p>Alex Juniper</p>")})
alex = env(user=boss)  # what follows is made by Alex
people = {}
for number, (name, job) in enumerate((("Dana Whitlock", "Nursery manager"), ("Owen Pryce", "Greenhouse lead"), ("Lena Marsh", "Cashier"),
                                      ("Theo Banks", "Delivery driver"), ("Priya Nand", "Plant care")), 2):
    login = name.split()[0].lower() + "@juniperlane.example"
    people[name] = alex["res.users"].with_context(no_reset_password=True).create({
        "name": name, "login": login, "email": login, "phone": f"+1 555-010{number}", "tz": "America/Chicago",
        "group_ids": [(6, 0, [env.ref("base.group_user").id, env.ref("base.group_partner_manager").id])]})
    people[name].partner_id.function = job

# The customers
CUSTOMERS = [
    ("Harbor Street Cafe", "orders@harborstreet.example", "Window boxes, planted new four times a year"),
    ("Maple Hill Library", "office@maplehill.example", "Reading garden behind the building"),
    ("Fern & Field Florist", "hello@fernandfield.example", "Buys cut greens every Tuesday"),
    ("Bayside Dental", "frontdesk@bayside.example", "Two large palms in the waiting room"),
    ("The Corner Bakery", "bread@cornerbakery.example", "Herbs in pots for the terrace"),
    ("Willow Park School", "garden@willowpark.example", "School garden, 40 raised beds"),
    ("Northside Apartments", "manager@northside.example", "Courtyard with twelve maples"),
    ("Clara Whitfield", "clara@whitfield.example", "Roses"),
    ("Marcus Lee", "marcus@leefamily.example", "Wants a hedge along the fence"),
    ("Joan Ibarra", "joan@ibarra.example", "Balcony plants, delivery to the third floor"),
]
customers = {name: alex["res.partner"].create({
    "name": name, "email": email, "phone": f"+1 555-01{40 + number}", "comment": note, "is_company": name.split()[0] not in ("Clara", "Marcus", "Joan"),
}) for number, (name, email, note) in enumerate(CUSTOMERS)}

for customer in customers.values():
    customer.sudo().message_ids.date = now - timedelta(days=3)

# A conversation. The customer means the program Odoo, so in the message the word stays.
cafe = customers["Harbor Street Cafe"]
for hours, author, body in (
    (26, cafe, "Hi Dana, we use Odoo at the cafe too. Can you send the plant list as a file that Odoo can read?"),
    (25, people["Dana Whitlock"].partner_id, "Of course. You get it as a spreadsheet, and the delivery is on Thursday."),
):
    message = cafe.sudo().with_context(mail_notify_author=False).message_post(
        body=Markup("<p>%s</p>") % body, author_id=author.id, email_from=author.email_formatted, message_type="comment", subtype_xmlid="mail.mt_note")
    message.date = now - timedelta(hours=hours)

env.cr.commit()
print("Ready. Now open Settings > Your brand, and use the pictures from demo/white_label.")
