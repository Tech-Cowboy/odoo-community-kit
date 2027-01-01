"""The people of a made-up garden center, Juniper Lane Nursery, and three leads that Odoo has before GoHighLevel is connected. One of them, June
Albrecht, was also in the GoHighLevel account of the video, so the preview found her there. Only for an empty test database.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/highlevel.py
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

today = datetime.now(ZoneInfo("America/Chicago")).date()  # what the people here call today. The server's day may be one ahead already
assert not env["crm.lead"].with_context(active_test=False).search_count([]), "This database already has leads. Use an empty one."
company, boss = env.company, env.ref("base.user_admin")
company.write({"name": "Juniper Lane Nursery", "email": "hello@juniperlane.example", "country_id": env.ref("base.us").id})
boss.write({"name": "Alex Juniper", "email": "alex@juniperlane.example", "tz": "America/Chicago", "notification_type": "inbox"})
boss.group_ids += env.ref("sales_team.group_sale_manager")

# Made-up companies: nothing to look up at Odoo's paid service.
env["ir.config_parameter"].set_str("crm.iap.lead.enrich.setting", "manual")
(env.ref("crm_iap_enrich.ir_cron_lead_enrichment", raise_if_not_found=False) or env["ir.cron"]).active = False

# Dana has a login in both programs, so her leads are hers in both. Owen is only in Odoo, Sam only in GoHighLevel.
users = {}
for name, rights in (("Dana Whitlock", "sales_team.group_sale_salesman_all_leads"), ("Owen Pryce", "sales_team.group_sale_salesman_all_leads")):
    login = name.split()[0].lower() + "@juniperlane.example"
    users[name.split()[0]] = env["res.users"].with_context(no_reset_password=True).create({
        "name": name, "login": login, "email": login, "tz": "America/Chicago", "notification_type": "inbox",
        "group_ids": [(6, 0, [env.ref("base.group_user").id, env.ref(rights).id])]})
if "odoobot_state" in env["res.users"]:
    env["res.users"].search([]).odoobot_state = "disabled"  # no chat with the bot in the message counter
for member in env["discuss.channel.member"].search([]):
    member._mark_as_read(max(member.channel_id.message_ids.ids, default=0))  # nor Odoo's welcome in the channel "General"

# The team that is there already keeps its own steps. Leads from GoHighLevel get teams of their own.
team, stages = env.ref("sales_team.team_sales_department"), {stage.name: stage for stage in env["crm.stage"].search([])}
team.name = "Garden center"
for who, stage, days, values, plan in (
        ("Owen", "New", 14, {"name": "Tomato plants for a school garden", "contact_name": "Nadia Rahman", "partner_name": "Birch Street School",
                             "email_from": "nadia@birchstreet.example", "phone": "(312) 555-0139", "expected_revenue": 210},
         ("Tell her which day we deliver", 3)),
        ("Dana", "New", 20, {"name": "Front bed by the road", "contact_name": "June Albrecht", "email_from": "june@albrecht.example",
                             "phone": "(312) 555-0127", "expected_revenue": 950}, None),
        ("Owen", "Qualified", 9, {"name": "Rental: six potted olive trees", "contact_name": "Marcus Hale", "partner_name": "Hale Catering",
                                  "email_from": "marcus@halecatering.example", "phone": "(312) 555-0117", "expected_revenue": 540},
         ("Send him two photos", 1))):
    lead = env["crm.lead"].with_context(mail_auto_subscribe_no_notify=True).create({
        **values, "type": "opportunity", "user_id": users[who].id, "team_id": team.id, "stage_id": stages[stage].id,
        "date_deadline": today + timedelta(days=days)})
    if plan:
        lead.with_context(mail_activity_quick_update=True).activity_schedule(
            "mail.mail_activity_data_call", summary=plan[0], date_deadline=today + timedelta(days=plan[1]), user_id=users[who].id)

env.cr.commit()
print("Ready. Open /odoo/gohighlevel to connect. Alex is admin, Dana and Owen have a login, first name @juniperlane.example, without a password.")
