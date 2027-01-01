{
    "name": "Nightly Backup",
    "summary": "Every night, the whole database and all files go to a place outside the server. If a night is missing, you hear about it",
    "version": "20.0.1.0.0",
    "category": "Administration",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "depends": ["mail"],
    "data": [
        "security/ir.access.csv",
        "data/cron.xml",
        "views/settings.xml",
        "views/message.xml",
        "views/menus.xml",
    ],
    "assets": {
        "web.assets_backend": ["nightly_backup/static/src/**/*"],
    },
    "uninstall_hook": "uninstall_hook",
    "application": True,
    "installable": True,
}
