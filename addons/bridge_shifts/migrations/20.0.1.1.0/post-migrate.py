from odoo import SUPERUSER_ID, api, fields


def migrate(cr, version):
    """What this version knows and the one before did not: which names stand in Enterprise, and that somebody who left doesn't fill a shift."""
    shifts = api.Environment(cr, SUPERUSER_ID, {})["staff.shift"].search([("stop", ">", fields.Datetime.now())])
    for shift in shifts.filtered("bridge_slot"):
        shift.with_context(from_bridge=True).bridge_who = shift._who()
    shifts.env.add_to_compute(shifts._fields["open_spots"], shifts)
