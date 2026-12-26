"""A made-up garden center, Juniper Lane Nursery, to try "My tasks" with. Only for an empty test database that has bridge_projects.

In the folder of the Staff Bridge, with this package next to it (docs/projects.md shows how to get there):

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < ../odoo-community-kit/demo/projects.py

It works on its own, without Enterprise. Once the bridge is connected, the projects with the tag "Crew" come on top of it.
"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from markupsafe import Markup

here = ZoneInfo("America/Chicago")
today = datetime.now(here).date()


def due(days, hour):
    """So many days from today, at this hour on the clock in the shop. Odoo keeps times in UTC."""
    return datetime.combine(today + timedelta(days=days), time(hour), here).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


assert not env["project.task"].search_count([("project_id", "!=", False)]), "This database already has tasks. Use an empty one."
env.company.name = "Juniper Lane Nursery"
env.company.partner_id.tz = "America/Chicago"

users = {}
for name, manages in (("Dana Whitlock", True), ("Owen Pryce", False), ("Lena Marsh", False), ("Theo Banks", False), ("Priya Nand", False)):
    login = name.split()[0].lower() + "@juniperlane.example"
    rights = [env.ref("base.group_user").id] + ([env.ref("project.group_project_manager").id] if manages else [])
    users[name.split()[0]] = env["res.users"].with_context(no_reset_password=True).create({
        "name": name, "login": login, "email": login, "tz": "America/Chicago", "group_ids": [(6, 0, rights)],
        "starts_on_tasks": not manages})
# Odoo greets every new user with a to-do about its To-do app. Nobody needs that on the list of a garden center.
env["project.task"].search([("project_id", "=", False), ("user_ids", "in", [user.id for user in users.values()])]).unlink()

project = env["project.project"].create({
    "name": "Garden center, every day", "user_id": users["Dana"].id, "privacy_visibility": "employees",
    "type_ids": [(0, 0, {"name": name, "sequence": at, "fold": name == "Done", "user_id": False}) for at, name in enumerate(["To do", "Doing", "Done"], 1)]})
stage = {one.name: one.id for one in project.type_ids}
tag = {name: env["project.tags"].create({"name": name, "color": color}).id for name, color in (("Outside", 4), ("Safety", 1), ("Shop", 3))}
tasks = {}
for name, who, days, hour, more in (
        # name, who has it, days from today (None is no date), hour, and whatever else there is to say
        ("Fix the drip line in greenhouse 2", ["Owen"], -2, 15, {
            "priority": "1", "tag_ids": [(4, tag["Outside"])],
            "description": "<p>It leaks at the third bench. New clips are in the blue box in the shed.</p>"}),
        ("Morning round: water greenhouse 1", ["Owen"], 0, 11, {"description": "<p>Seedlings first, then the ferns. The cacti only on Mondays.</p>"}),
        ("Turn the compost", ["Owen", "Theo"], 3, 14, {"tag_ids": [(4, tag["Outside"])]}),
        ("Read the manual of the new heater", ["Owen"], None, 0, {}),
        ("Clean the vents", ["Owen"], -1, 12, {"state": "1_done", "stage_id": stage["Done"]}),
        ("Count the till", ["Lena"], 0, 18, {"tag_ids": [(4, tag["Shop"])]}),
        ("New price tags for the herbs", ["Lena"], 1, 12, {"tag_ids": [(4, tag["Shop"])]}),
        ("Ask about lost gloves", ["Lena"], -4, 12, {}),
        ("Check the van's tires", ["Theo"], -1, 9, {"priority": "1", "tag_ids": [(4, tag["Safety"])]}),
        ("Deliver six ficus to the library", ["Theo"], 0, 14, {"stage_id": stage["Doing"], "description": "<p>Side entrance. Ask for the caretaker.</p>"}),
        ("Pick up terracotta pots", ["Theo"], 2, 10, {}),
        ("Repot the orchids", ["Priya"], 0, 16, {"stage_id": stage["Doing"]}),
        ("Check the roses for aphids", ["Priya"], 2, 12, {"tag_ids": [(4, tag["Outside"])]}),
        ("Write care cards for the ferns", ["Priya", "Lena"], 12, 12, {}),
        ("Plan the staff lunch", ["Dana"], 6, 12, {}),
        ("Renew the first aid kit", [], 5, 12, {"tag_ids": [(4, tag["Safety"])]})):
    tasks[name] = env["project.task"].with_context(mail_auto_subscribe_no_notify=True).create({
        "name": name, "project_id": project.id, "stage_id": stage["To do"], "user_ids": [(6, 0, [users[one].id for one in who])],
        "date_deadline": False if days is None else due(days, hour), **more})
tasks["Turn the compost"].write({"recurring_task": True, "repeat_interval": 1, "repeat_unit": "week", "repeat_type": "forever"})


def note(task, who, text):
    tasks[task].with_user(users[who]).sudo().message_post(body=Markup("<p>%s</p>") % text, message_type="comment", subtype_xmlid="mail.mt_note")


note("Fix the drip line in greenhouse 2", "Dana", "The plumber can't come before next week. Can you patch it until then?")
note("Fix the drip line in greenhouse 2", "Owen", "Yes. I need two more clips.")
note("Deliver six ficus to the library", "Dana", "They close at 3 today.")

env.cr.commit()
print("Ready. Log in as owen@juniperlane.example and look at My tasks, or as dana@juniperlane.example and open Project.")
print("Give them a password first, under Settings > Users & Companies > Users.")
