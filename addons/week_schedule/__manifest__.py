{
    "name": "Week Schedule",
    "version": "20.0.1.2.0",
    "summary": "Who works when: a week you can drag, everybody's usual week, copy last week, and a view made for phones",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Human Resources",
    "depends": ["hr", "mail", "web_timebar"],
    "data": ["security/ir.access.csv", "data/cron.xml", "views/shift.xml", "views/told.xml", "views/print.xml"],
    "assets": {"web.assets_backend": ["week_schedule/static/src/*"]},
    "application": True,
}
