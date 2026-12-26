from . import controllers, models


def keep_no_positions(env):
    """Odoo can keep the position, the internet address and the browser of everybody who clocks in. "Never keep where somebody was"
    starts switched on, so that switch of Odoo's goes off. Both are in the settings, one below the other."""
    companies = env["res.company"].with_context(active_test=False)  # one that is archived may come back
    companies.search([("attendance_device_tracking", "=", True)]).attendance_device_tracking = False
