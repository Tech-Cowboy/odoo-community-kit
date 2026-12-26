{
    "name": "Bridge: Door",
    "version": "20.0.1.0.0",
    "summary": "Tickets sold in Enterprise, guests checked in at the door in Community",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Marketing/Events",
    "depends": ["bridge_base"],
    "data": ["security/door.xml", "security/ir.access.csv", "views/event.xml"],
    "assets": {"web.assets_backend": ["bridge_events/static/src/*"]},
    "application": True,
}
