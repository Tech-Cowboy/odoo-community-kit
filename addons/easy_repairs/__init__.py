from . import controllers, models


def uninstall_hook(env):
    """Odoo forgets the fields but keeps the files. Photos that nobody can see any more should not stay behind."""
    env["ir.attachment"].search([("res_model", "in", ("maintenance.request", "maintenance.equipment")), ("res_field", "in", ("photo", "photo_small"))]).unlink()
