{
    "name": "Manager Page",
    "version": "20.0.1.1.0",
    "summary": "Everything that waits for a manager on one page, with the answer right there",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Productivity",
    "depends": ["mail"],
    "data": ["security/groups.xml", "security/ir.access.csv", "data/areas.xml", "views/areas.xml"],
    "assets": {"web.assets_backend": ["manager_page/static/src/colors.scss", "manager_page/static/src/*"]},
    "application": True,
}
