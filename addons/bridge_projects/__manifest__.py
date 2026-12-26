{
    "name": "Bridge: Projects",
    "version": "20.0.1.0.0",
    "summary": "Projects planned in Enterprise, tasks ticked off in Community",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Services/Project",
    "depends": ["bridge_base", "project"],
    "data": ["data/settings.xml", "views/project.xml", "views/settings.xml", "views/my_tasks.xml"],
    "assets": {"web.assets_backend": ["bridge_projects/static/src/*"]},
    "uninstall_hook": "uninstall_hook",
    "application": True,
}
