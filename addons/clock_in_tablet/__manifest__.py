{
    "name": "Clock in: Tablet at the Wall",
    "version": "20.0.1.0.0",
    "summary": "One tablet for everybody without a phone: tap your name, and you're in",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Human Resources/Attendances",
    "depends": ["clock_in_place"],
    "data": ["security/ir.access.csv", "views/tablet.xml", "views/page.xml"],
    "assets": {
        # Odoo's kiosk brings what a page without a login needs. Ours is a page of its own next to it, Odoo's stays as it is.
        "clock_in_tablet.assets": [
            ("include", "hr_attendance.assets_public_attendance"),
            "clock_in_tablet/static/src/*",
        ],
    },
}
