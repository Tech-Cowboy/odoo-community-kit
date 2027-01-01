import secrets
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.orm.models import NO_ACCESS


class ResCompany(models.Model):
    _inherit = "res.company"

    here_everybody = fields.Boolean("Everybody sees who is here", help="Everybody else than managers only sees who is here, not since when, and not who is late.")
    here_late = fields.Integer("Minutes until somebody is late", default=10)
    here_key = fields.Char(groups=NO_ACCESS, copy=False, index="btree_not_null")  # the address of the screen on the wall ends with it
    here_tz = fields.Char(groups=NO_ACCESS, copy=False)  # the clock of that screen, if the company is still on UTC

    @api.constrains("here_late")
    def _check_here_late(self):
        if any(not 0 <= company.here_late <= 240 for company in self):
            raise ValidationError(_("Late after: please choose a number from 0 to 240 minutes."))

    def write(self, vals):
        done = super().write(vals)
        if "here_everybody" in vals:
            self.env.transaction.invalidate_ormcache("default")  # Odoo remembers who has which menus
        return done

    def _here_new_key(self):
        """The old address is worth nothing from now on."""
        self.sudo().write({"here_key": secrets.token_urlsafe(24), "here_tz": self._here_zone().key})

    # ------------------------------------------------------------ days and times
    def _here_zone(self):
        """A new Odoo is on UTC, wherever it is, and most people never change that. Then the clock of whoever is looking counts."""
        names = (self.tz, self.env.context.get("tz"), self.env.user.tz, self.sudo().here_tz)
        return ZoneInfo(next((name for name in names if name and name != "UTC"), "UTC"))

    def _here_day(self, date=None):
        """From midnight to midnight on that clock, as Odoo keeps times. Also right on the two nights when the clocks change."""
        zone = self._here_zone()
        date = date or fields.Datetime.now().replace(tzinfo=UTC).astimezone(zone).date()
        return tuple(datetime.combine(day, time(), zone).astimezone(UTC).replace(tzinfo=None) for day in (date, date + timedelta(days=1)))


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    here_everybody = fields.Boolean(related="company_id.here_everybody", readonly=False)
    here_late = fields.Integer(related="company_id.here_late", readonly=False)
