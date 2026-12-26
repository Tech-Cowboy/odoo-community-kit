{
    "name": "Tidy Screens",
    "version": "20.0.1.0.1",
    "summary": "Boards, lists and forms that are easier to read, with a switch for every user",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Productivity",
    "depends": ["web"],
    "data": ["views/res_users.xml"],
    "assets": {
        "web.assets_backend": [
            "web_tidy/static/src/*.js",
            "web_tidy/static/src/*.scss",
            # Right behind the file it adds to, and so before every app that builds its own column head on it.
            # At the end of the list, only the boards without a head of their own would get it.
            ("after", "web/static/src/views/kanban/kanban_header.xml", "web_tidy/static/src/boards.xml"),
        ],
    },
}
