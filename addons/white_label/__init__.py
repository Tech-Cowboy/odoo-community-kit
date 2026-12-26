from . import controllers, models


def uninstall_hook(env):
    """Everything goes back to how it was. The colors and the assistant are the only things stored outside of this module."""
    env["white.label"].sudo().search([]).write({"in_use": False})
