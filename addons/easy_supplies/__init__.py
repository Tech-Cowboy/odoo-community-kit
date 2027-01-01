from . import controllers, models


def uninstall_hook(env):
    """What Odoo wouldn't take away by itself: the photos that people sent, and what was chosen in the settings."""
    ours = [("res_model", "in", ("easy.supply.report", "easy.supply.photo"))]
    env["ir.attachment"].search([*ours, "|", ("res_field", "=", False), ("res_field", "!=", False)]).unlink()  # without the second part, Odoo leaves out photos
    env["ir.config_parameter"].search([("key", "in", ("easy_supplies.everybody", "easy_supplies.morning", "easy_supplies.soon"))]).unlink()
