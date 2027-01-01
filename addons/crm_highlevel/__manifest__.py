{
    "name": "GoHighLevel in CRM",
    "version": "20.0.1.0.1",
    "summary": "Leads from GoHighLevel in Odoo's CRM, with pipelines, steps, notes and follow-ups the same on both sides",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Sales/CRM",
    "depends": ["crm"],
    "data": ["security/ir.access.csv", "data/cron.xml", "views/lead.xml", "views/page.xml", "views/settings.xml"],
    "assets": {"web.assets_backend": ["crm_highlevel/static/src/*"]},
}
