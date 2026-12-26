{
    "name": "Staff Expenses",
    "version": "20.0.1.0.1",
    "summary": "Money people spent for work, with a photo of the receipt, approved and paid back. Without the accounting app",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Human Resources",
    "depends": ["staff_own"],
    "data": ["security/ir.access.csv", "views/cost.xml", "views/settings.xml"],
    "assets": {"web.assets_backend": ["staff_costs/static/src/*"]},
    "application": True,
}
