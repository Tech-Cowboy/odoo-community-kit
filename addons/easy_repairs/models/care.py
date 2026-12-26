"""Regular care comes up again by itself.

Odoo's Maintenance can repeat a request too. It adds the days to the time in UTC, so what is meant for 8 in the morning comes at 7 or at 9
after the clocks change. It adds them to the old date, so a daily check that nobody did for a week is late again as soon as it's done. And
it makes another one each time somebody presses "Done". Here the next one keeps its time by the clock on the wall, lies after today, and is
made once. Who likes Odoo's own way better switches this off in the settings."""
from datetime import timedelta
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models

from .request import OPEN


class MaintenanceRequest(models.Model):
    _inherit = "maintenance.request"

    rhythm = fields.Char("Comes Again", compute="_compute_rhythm")
    next_id = fields.Many2one("maintenance.request", "The Next One", copy=False, readonly=True, index="btree_not_null")
    repeat_day = fields.Integer(help="Day of the month it is meant for. What is due on the 31st comes on February 28, and on March 31 again.")

    @api.depends("maintenance_type", "recurring_maintenance", "repeat_interval", "repeat_unit")
    def _compute_rhythm(self):
        _ = self.env._
        one = {"day": _("Every day"), "week": _("Every week"), "month": _("Every month"), "year": _("Every year")}
        more = {"day": _("Every %s days"), "week": _("Every %s weeks"), "month": _("Every %s months"), "year": _("Every %s years")}
        for request in self:
            repeats = request.maintenance_type == "preventive" and request.recurring_maintenance and request.repeat_unit
            request.rhythm = repeats and (one[repeats] if request.repeat_interval == 1 else more[repeats] % request.repeat_interval)

    def copy(self, default=None):
        if self.env.context.get("easy_repairs_no_copy"):
            return self.browse()  # this is Odoo's own repeat, in the middle of "write": ours comes right after it
        return super().copy(default)

    def _regular_care_finished_by(self, vals):
        if vals.get("state") not in ("done", "cancelled") or vals.get("recurring_maintenance") is False or not self._switched_on("care"):
            return self.browse()
        return self.filtered(lambda request: request.state in OPEN and request.rhythm)

    def _wall_clock(self):
        """The zone the hours are meant in: the company's. When that was never set it says UTC, and the zone of whoever is asking is used."""
        zone = self.company_id.tz if "tz" in self.company_id._fields else False
        return ZoneInfo(zone if zone and zone != "UTC" else self.env.user.tz or "UTC")

    def _next_date(self):
        """When it is due after today, in UTC, and the day of the month it is meant for."""
        zone = self._wall_clock()
        utc = ZoneInfo("UTC")
        now = fields.Datetime.now().replace(tzinfo=utc).astimezone(zone)
        due = (self.schedule_date or fields.Datetime.now()).replace(tzinfo=utc).astimezone(zone).replace(tzinfo=None)
        is_last_of_month = (due + timedelta(days=1)).month != due.month
        day = max(due.day, self.repeat_day) if is_last_of_month else due.day
        times = 1
        while True:
            step = {f"{self.repeat_unit}s": self.repeat_interval * times}
            if self.repeat_unit in ("month", "year"):
                step["day"] = day  # relativedelta takes the last day of a month that is shorter
            following = due + relativedelta(**step)
            if following.date() > now.date():
                return following.replace(tzinfo=zone).astimezone(utc).replace(tzinfo=None), following.date(), day
            times += 1

    def _plan_next(self):
        for request in self.sudo().filtered(lambda request: not request.next_id):
            start, date, day = request._next_date()
            if request.repeat_type == "until" and request.repeat_until and date > request.repeat_until:
                continue
            lasts = request.schedule_end - request.schedule_date if request.schedule_date else timedelta(hours=1)
            request.next_id = request.with_context(easy_repairs_no_copy=False, easy_repairs_quiet=True).copy({
                "schedule_date": start, "schedule_end": start + lasts, "repeat_day": day,
            })

    def _forget_next(self):
        """Opened again: the next one goes, unless somebody did something with it already."""
        following = self.sudo().next_id
        if following and following.state in OPEN and following._is_untouched():
            following.unlink()

    def _is_untouched(self):
        """Nothing happened to it since it was made. Odoo gives it a new date when it's changed, but not for a note, a file or an activity."""
        files = self.env["ir.attachment"].search([("res_model", "=", self._name), ("res_id", "=", self.id)], limit=1)
        return self.write_date == self.create_date and not files and not self.activity_ids and all(note.create_date == self.create_date for note in self.message_ids)
