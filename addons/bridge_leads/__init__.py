from . import models


def uninstall_hook(env):
    """Forget which leads travel. If this is ever installed again, it starts with "No leads", like the first time."""
    env["ir.config_parameter"].search([("key", "in", ("bridge_leads.which", "bridge_leads.teams"))]).unlink()
