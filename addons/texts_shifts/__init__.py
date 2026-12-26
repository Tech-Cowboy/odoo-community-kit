from . import models


def told_already(env):
    """What is planned when this gets installed is no news to anybody."""
    for shift in env["staff.shift"].search([("employee_ids", "!=", False)]):
        shift.told = shift._now()
