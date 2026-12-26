{
    "name": "Bridge: Safety net",
    "version": "20.0.1.0.0",
    "summary": "Shows if both databases are in step, says so once when they are not, and holds back mass deletions",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Human Resources",
    "depends": ["bridge_base"],
    "data": ["security/ir.access.csv", "data/cron.xml", "views/health.xml", "views/queue.xml", "views/settings.xml"],
    "uninstall_hook": "uninstall_hook",
}
