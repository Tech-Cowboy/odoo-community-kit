from . import models


def uninstall_hook(env):
    """The hourly comparison goes on without us, the way the Staff Bridge set it up."""
    cron = env.ref("staff_bridge.cron_compare", raise_if_not_found=False)
    if cron:
        cron.code = "model._compare() if env['ir.config_parameter'].sudo().get_str('staff_bridge.key') else None"
