{
    "name": "Bridge: Leads",
    "version": "20.0.1.0.0",
    "summary": "Leads come in at Odoo Enterprise, people follow up on them in Community, and both sides show the same",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Sales/CRM",
    "depends": ["bridge_base", "crm"],
    "data": ["security/ir.access.csv", "views/lead.xml", "views/settings.xml"],
    "uninstall_hook": "uninstall_hook",
}
