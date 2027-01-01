{
    "name": "Week Schedule for the Bridge",
    "version": "20.0.1.0.2",
    "summary": "The week schedule works with the shifts that go to and from Odoo Enterprise",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Human Resources",
    "depends": ["week_schedule", "bridge_shifts"],
    "data": ["views/shift.xml"],
    "auto_install": True,
    "uninstall_hook": "uninstall_hook",
}
