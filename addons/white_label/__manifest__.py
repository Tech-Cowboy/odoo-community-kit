{
    "name": "White Label",
    "version": "20.0.1.0.1",
    "summary": "Your own name, logo and colors: login page, browser tab, phone app, emails and menus",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Productivity",
    "depends": ["mail"],
    "data": ["security/ir.access.csv", "views/pages.xml", "views/emails.xml", "views/settings.xml"],
    "assets": {
        "web.assets_backend": [
            "white_label/static/src/words.js",
            "white_label/static/src/webclient.js",
            "white_label/static/src/webclient.scss",
            "white_label/static/src/preview/*",
        ],
        "web.assets_frontend": ["white_label/static/src/words.js", "white_label/static/src/login.scss"],
    },
    "uninstall_hook": "uninstall_hook",
}
