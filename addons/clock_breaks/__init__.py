from . import controllers, models


def keep_odoos_breaks(env):
    """Odoo can ask for the break when somebody clocks out ("Break Management on Checkout"). Whoever uses that already keeps it: together
    with our button, a break would count twice. Our meal break is switched on in the settings, and that switches Odoo's off."""
    env["res.company"].search([("attendance_break_management", "=", True)]).break_meal = False
