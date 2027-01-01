"""The tasks of a plan are Odoo's own tasks. They only say on top how far they are from the event."""

from odoo import api, fields, models

from ..clock import local, zone_of


class ProjectTask(models.Model):
    _inherit = "project.task"

    event_when = fields.Char("For the event", compute="_compute_event_when", compute_sudo=True)

    @api.depends("project_id.event_id.date_begin", "project_id.event_id.name", "date_deadline")
    def _compute_event_when(self):
        """Read from the task as it is kept: somebody without rights in Events could otherwise ask with the number of any project."""
        for task in self:
            event = task._origin.project_id.event_id
            days = task._origin._days_from_event()
            task.event_when = event.name
            if event and days is not None:
                task.event_when = self.env._("%(when)s: %(event)s", when=self._distance_in_words(days), event=event.name)

    def _days_from_event(self):
        """Below zero before the event, 0 on the day itself."""
        event = self.sudo().project_id.event_id
        if not event or not self.date_deadline:
            return None
        zone = zone_of(event)
        return (local(self.date_deadline, zone).date() - local(event.date_begin, zone).date()).days

    @api.model
    def _distance_in_words(self, days):
        text = self.env._
        if not days:
            return text("On the day")
        if abs(days) == 1:
            return text("The day before") if days < 0 else text("The day after")
        return text("%s days before", -days) if days < 0 else text("%s days after", days)
