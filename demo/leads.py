"""The people of a made-up garden center, Juniper Lane Nursery, who follow up on leads. For the Community side, only for an empty test database.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d staff --http-port 8099' < demo/leads.py
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

today = datetime.now(ZoneInfo("America/Chicago")).date()  # what the people here call today. The server's day may be one ahead already
assert not env["crm.lead"].with_context(active_test=False).search_count([]), "This database already has leads. Use an empty one."
company, boss = env.company, env.ref("base.user_admin")
company.write({"name": "Juniper Lane Nursery", "email": "hello@juniperlane.example"})
boss.write({"name": "Alex Juniper", "email": "alex@juniperlane.example", "tz": "America/Chicago"})
boss.group_ids += env.ref("sales_team.group_sale_manager")

# Made-up companies: nothing to look up at Odoo's paid service. The settings page goes by the second line.
env["ir.config_parameter"].set_str("crm.iap.lead.enrich.setting", "manual")
(env.ref("crm_iap_enrich.ir_cron_lead_enrichment", raise_if_not_found=False) or env["ir.cron"]).active = False

users, own, everybody = {}, "sales_team.group_sale_salesman", "sales_team.group_sale_salesman_all_leads"
for name, job, rights in (("Dana Whitlock", "Nursery manager", everybody), ("Owen Pryce", "Greenhouse lead", own),
                          ("Lena Marsh", "Cashier", own), ("Priya Nand", "Plant care", own)):
    login = name.split()[0].lower() + "@juniperlane.example"
    users[name.split()[0]] = user = env["res.users"].with_context(no_reset_password=True).create({
        "name": name, "login": login, "email": login, "tz": "America/Chicago", "group_ids": [(6, 0, [env.ref("base.group_user").id, env.ref(rights).id])]})
    if not env["hr.employee"].search_count([("work_email", "=", login)]):
        env["hr.employee"].create({"name": name, "job_title": job, "user_id": user.id, "work_email": login})

# Three that were made here: somebody at the counter, and two phone calls. The last line is what to do next, and in how many days.
stages, team = {stage.name: stage for stage in env["crm.stage"].search([])}, env.ref("sales_team.team_sales_department")
for who, stage, days, values, plan in (
        ("Lena", "New", 12, {"name": "Rental: six potted olive trees", "contact_name": "Marcus Hale", "partner_name": "Hale Catering",
                             "email_from": "marcus@halecatering.example", "phone": "(312) 555-0117", "expected_revenue": 540,
                             "description": "<p>For a dinner on their terrace. Needs them Thursday to Sunday.</p>"},
         ("Send him two photos", 1)),
        ("Owen", "Qualified", 20, {"name": "Hedge along a driveway", "contact_name": "June Abara", "email_from": "june@abara.example",
                                   "phone": "(312) 555-0126", "expected_revenue": 1280, "description": "<p>About 60 feet. Wants something evergreen.</p>"},
         ("Ask how high it should get", 0)),
        ("Owen", "New", 30, {"name": "Tomato plants for a school garden", "contact_name": "Nadia Rahman", "partner_name": "Birch Street School",
                             "email_from": "nadia@birchstreet.example", "phone": "(312) 555-0139", "expected_revenue": 210,
                             "description": "<p>Thirty children, one plant each. After the last frost.</p>"},
         ("Tell her which day we deliver", 3))):
    lead = env["crm.lead"].with_context(mail_auto_subscribe_no_notify=True).create({
        **values, "type": "opportunity", "user_id": users[who].id, "team_id": team.id, "stage_id": stages[stage].id,
        "date_deadline": today + timedelta(days=days), "priority": "1" if stage == "Qualified" else "0"})
    lead.with_context(mail_activity_quick_update=True).activity_schedule(
        "mail.mail_activity_data_call", summary=plan[0], date_deadline=today + timedelta(days=plan[1]), user_id=users[who].id)

env.cr.commit()
print("Ready. Open /odoo/crm. Dana, Owen, Lena and Priya have a login, first name @juniperlane.example, without a password. Alex is admin.")
