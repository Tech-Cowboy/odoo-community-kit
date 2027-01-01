"""The day by the minute: one line for everything that happens. All times are kept in UTC and shown in the time zone of the event."""

from odoo import api, fields, models

from ..clock import local, on_the_clock


class EventPlanMoment(models.Model):
    _name = "event.plan.moment"
    _description = "Line of the day of an event"
    _order = "start, id"

    event_id = fields.Many2one("event.event", "Event", required=True, index=True, ondelete="cascade")
    name = fields.Char("What happens", required=True, copy=True)
    start = fields.Datetime("Starts", required=True)
    meant = fields.Datetime("Meant for", copy=False, help="On the clock at the event. Only for a time that this night doesn't have, because the clocks go forward.")
    minutes = fields.Integer("Lasts", help="In minutes. 0: until the next line.")
    who = fields.Char("Who", help="More than one? Separate the names with commas.")
    place = fields.Char("Where")
    note = fields.Char("Good to know")
    team_only = fields.Boolean("Only for the team", help="Crew and partners don't see this line on their page.")

    _minutes_positive = models.Constraint("CHECK(minutes >= 0 AND minutes <= 2880)", "A line lasts between 0 minutes and two days.")

    @api.model
    def _names(self, who):
        """ "Dana, Owen" is two people. The same name twice is one."""
        return list(dict.fromkeys(name for part in (who or "").replace(";", ",").split(",") if (name := " ".join(part.split()))))

    @api.model
    def _at(self, there, zone):
        """What to write for a line that should start at this time on the clock at the event."""
        start, meant = on_the_clock(there, zone)
        return {"start": start, "meant": meant}

    def _on_the_clock(self, zone):
        return self.meant or local(self.start, zone)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("event_id"):
                self.env["event.event"].browse(vals["event_id"]).check_access("write")
        return super().create(vals_list)

    def write(self, vals):
        # A line may only sit on an event you can change, so nobody moves one into another company's event from the outside.
        if vals.get("event_id"):
            self.env["event.event"].browse(vals["event_id"]).check_access("write")
        if "start" in vals and "meant" not in vals:
            start = fields.Datetime.to_datetime(vals["start"])
            for moment in self.filtered("meant"):
                moment.meant += start - moment.start  # a quarter of an hour later, or that undone: what was meant goes along
        return super().write(vals)
