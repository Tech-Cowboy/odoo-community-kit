{
    "name": "Clock in: Breaks",
    "version": "20.0.1.0.1",
    "summary": "A break button next to the clock, a reminder before the meal break is due, and a page with everybody's breaks",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Human Resources/Attendances",
    "depends": ["hr_attendance"],
    "data": ["security/ir.access.csv", "data/cron.xml", "views/attendance.xml", "views/page.xml", "views/settings.xml"],
    "assets": {
        "web.assets_backend": ["clock_breaks/static/src/break_time.js", "clock_breaks/static/src/menu/*", "clock_breaks/static/src/page/*"],
        # Only used if "Clock in: Tablet at the Wall" is installed. Without it, nobody ever loads this bundle. It starts like that one does,
        # because Odoo may put our files before its own.
        "clock_in_tablet.assets": [
            ("include", "hr_attendance.assets_public_attendance"),
            "clock_breaks/static/src/break_time.js",
            "clock_breaks/static/src/tablet/*",
        ],
    },
    "post_init_hook": "keep_odoos_breaks",
}
