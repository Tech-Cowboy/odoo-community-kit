{
    "name": "Pay Sheets to Gusto",
    "version": "20.0.1.0.0",
    "summary": "Puts approved hours into the draft payroll in Gusto, through the command-line tool that Gusto publishes",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Human Resources",
    "depends": ["pay_sheets"],
    "data": ["security/ir.access.csv", "views/templates.xml", "views/person.xml", "views/send.xml", "views/pay_sheet.xml", "views/connection.xml"],
    "assets": {"web.assets_backend": ["pay_sheets_gusto/static/src/gusto.scss"]},
    "application": True,
}
