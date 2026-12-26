"""Made-up points and workshops, to look at the pages without an Enterprise. Only for an empty test database with bridge_points.
"Book it" needs the real server action, so here it only says that it didn't work.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d test --http-port 8099' < demo/points.py
"""
from datetime import timedelta

from odoo import fields

assert not env["staff.points"].search_count([]) and not env["staff.workshop"].search_count([]), "There are points already. Use an empty database."
people = {}
for name, points in (("Owen Pryce", 120), ("Priya Nand", 150), ("Lena Marsh", 40)):
    login = name.split()[0].lower() + "@juniperlane.example"
    user = env["res.users"].with_context(no_reset_password=True).create({"name": name, "login": login, "email": login, "tz": "America/Chicago", "group_ids": [(6, 0, [env.ref("base.group_user").id])]})
    people[name] = env["hr.employee"].create({"name": name, "user_id": user.id, "work_email": login})
    env["staff.points"].create({"employee_id": people[name].id, "points": points})
first = fields.Datetime.now().replace(hour=23, minute=0, second=0, microsecond=0) + timedelta(days=9)
for number, (name, price, left, days, going) in enumerate((("Terrariums in an evening", 100, 5, 0, ["Priya Nand"]), ("Grafting fruit trees", 150, 8, 3, []), ("Houseplant first aid", 50, 0, 6, ["Lena Marsh"])), 1):
    start = first + timedelta(days=days)
    env["staff.workshop"].create({"number": number, "name": name, "start": start, "stop": start + timedelta(hours=2), "place": "Greenhouse 2, Juniper Lane", "price": price, "limited": True, "left": left,
                                  "employee_ids": [(6, 0, [people[one].id for one in going])]})
env.cr.commit()
print("Three people, three workshops. Give Owen a password under Settings > Users, and look at Points as him.")
