{
    "name": "Phone Bar",
    "version": "20.0.1.0.0",
    "summary": "A bar at the bottom of the phone, with the four places you use most and all your apps",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Productivity",
    "depends": ["base_setup"],  # it comes with every Odoo, and has the settings page for the company
    "data": ["views/res_config_settings.xml", "views/res_users.xml"],
    "assets": {"web.assets_backend": ["web_phone_bar/static/src/*"]},
}
