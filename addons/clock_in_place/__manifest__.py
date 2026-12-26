{
    "name": "Clock in at Work",
    "version": "20.0.1.0.0",
    "summary": "Staff clock in on their own phone, but only when they are at work",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Human Resources/Attendances",
    "depends": ["hr_attendance"],
    "data": ["security/ir.access.csv", "views/place.xml", "views/attendance.xml", "views/employee.xml", "views/settings.xml"],
    "assets": {
        "web.assets_backend": [
            "clock_in_place/static/src/where.js",
            "clock_in_place/static/src/clock.js",
            "clock_in_place/static/src/clock.xml",
            "clock_in_place/static/src/clock.scss",
            "clock_in_place/static/src/place.js",
            "clock_in_place/static/src/place.xml",
        ],
        "hr_attendance.assets_public_attendance": ["clock_in_place/static/src/where.js", "clock_in_place/static/src/kiosk.js"],
    },
    "post_init_hook": "keep_no_positions",
}
