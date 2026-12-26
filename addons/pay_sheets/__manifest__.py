{
    "name": "Pay Sheets",
    "version": "20.0.1.0.0",
    "summary": "Everybody's hours for one pay period, checked, approved and ready for payroll",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Human Resources",
    "depends": ["hr_attendance", "hr_holidays"],
    "data": ["security/groups.xml", "security/ir.access.csv", "views/pay_sheet.xml", "views/settings.xml"],
    "assets": {"web.assets_backend": ["pay_sheets/static/src/**/*"]},
    "application": True,
}
