from . import models


def uninstall_hook(env):
    """The view itself goes, and the timelines of all packages with it: no action may ask for one any more."""
    env["ir.actions.act_window"]._timebar_leave()
