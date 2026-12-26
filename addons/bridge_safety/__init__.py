from . import models


def uninstall_hook(env):
    """What still waits for a yes must not be forgotten: it was deleted on one side, and is still there on the other. And the hourly comparison
    goes on without us, the way the Staff Bridge set it up."""
    for job in env["staff.bridge.job"].search([("state", "=", "held")]):
        job.write({"state": "failed", "result": f"Not removed yet: {job.result}. It was waiting for a yes when the safety net was uninstalled. Try again removes it."})
    cron = env.ref("staff_bridge.cron_compare", raise_if_not_found=False)
    if cron and hasattr(env["staff.bridge.job"], "_compare_by_the_clock"):  # since version 20.0.1.1.0 of the Staff Bridge
        cron.code = "model._compare_by_the_clock()"
    elif cron:
        cron.code = "model._compare() if env['ir.config_parameter'].sudo().get_str('staff_bridge.key') else None"
