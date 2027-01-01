"""Wrong PINs. Four digits are quickly tried out by somebody who stands in front of a tablet all evening, so after a few wrong ones, this
person's button waits. Only theirs: everybody else goes on clocking in."""
from datetime import timedelta

from odoo import fields, models
from odoo.tools import SQL

FREE = 5  # wrong PINs in a row before anybody waits
LONGEST = 15  # minutes
FORGOTTEN = 12  # hours without a wrong one, and it starts from the beginning


class ClockTabletWrong(models.Model):
    _name = "clock.tablet.wrong"
    _description = "Wrong PINs at a Tablet"
    _order = "last desc, id desc"

    employee_id = fields.Many2one("hr.employee", "Name", required=True, readonly=True, ondelete="cascade")
    tablet_id = fields.Many2one("clock.tablet", required=True, readonly=True, index=True, ondelete="cascade")  # where it was the last time
    company_id = fields.Many2one(related="tablet_id.company_id", store=True)
    wrong = fields.Integer("Wrong PINs", readonly=True)
    last = fields.Datetime("Last one", readonly=True)
    until = fields.Datetime("Waits until", readonly=True)
    waits = fields.Boolean(compute="_compute_waits")

    _once = models.Constraint("UNIQUE (employee_id)", "Each person is counted once.")

    def _compute_waits(self):
        now = fields.Datetime.now()
        for one in self:
            one.waits = bool(one.until and one.until > now)

    def _try(self, tablet, employee, right):
        """Somebody typed in a PIN. Returns until when this person has to wait, and then the PIN doesn't count, also if it was the right one.
        The line in the database is locked first: whoever sends a hundred PINs at once has them counted one after the other."""
        now = fields.Datetime.now()
        self.env.cr.execute(SQL("SELECT id FROM clock_tablet_wrong WHERE employee_id = %s FOR UPDATE", employee.id))
        found = self.sudo().browse(row[0] for row in self.env.cr.fetchall())
        found.invalidate_recordset()
        if found.until and found.until > now:
            return found.until
        if right:
            found.unlink()
            return False
        count = found.wrong + 1 if found and found.last > now - timedelta(hours=FORGOTTEN) else 1
        until = count >= FREE and now + timedelta(minutes=min(2 ** (count - FREE), LONGEST))
        # Two first ones at the same moment: the database takes one, and Odoo asks again for the other.
        values = {"tablet_id": tablet.id, "wrong": count, "last": now, "until": until}
        found.write(values) if found else found.create({**values, "employee_id": employee.id})
        return until

    def action_let_in(self):
        """A manager stands next to them. The count starts again."""
        self.check_access("unlink")
        self.sudo().unlink()
