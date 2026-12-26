from . import models


def uninstall_hook(env):
    """What the bridge noted for itself in the settings goes when it goes."""
    env["ir.config_parameter"].search([("key", "=like", "bridge_projects.%")]).unlink()
