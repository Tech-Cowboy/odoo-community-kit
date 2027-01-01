{
    "name": "Here Today",
    "version": "20.0.1.0.0",
    "summary": "One page that says who is here, who is on a break, who is late and who is off. Also for a big screen on the wall",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Human Resources/Attendances",
    "depends": ["hr_attendance", "hr_holidays"],
    "data": ["views/page.xml", "views/wall.xml", "views/settings.xml"],
    "assets": {
        "web.assets_backend": ["here_today/static/src/groups.js", "here_today/static/src/page/*"],
        # Odoo's kiosk brings what a page without a login needs. Ours is a page of its own, Odoo's stays as it is.
        "here_today.assets_wall": [
            ("include", "hr_attendance.assets_public_attendance"),
            "here_today/static/src/groups.js",
            "here_today/static/src/wall/*",
        ],
    },
    "application": True,
}
