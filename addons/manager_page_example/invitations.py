from odoo import _, fields, models


class Invitations(models.AbstractModel):
    _name = "manager.part.invitations"  # any name that nobody else has
    _inherit = "manager.part"  # this puts it on the page
    _description = "Invitations without an answer"
    _waits_in = "calendar.attendee"  # the model that the rows come from
    _area = "manager_page.area_team"  # the heading that it stands under
    _icon = "calendar_today"
    _first = "event_id desc"  # the next meeting on top. Odoo's own order for meetings begins with the last one, so this turns it around

    def _title(self):
        return _("Invitations you haven't answered")

    def _waiting(self):
        """What waits, as a search domain. What was called off is archived. What repeats would be a row for each week, so the calendar has that."""
        meeting = [("active", "=", True), ("start", ">", fields.Datetime.now()), ("recurrence_id", "=", False)]
        return [("partner_id", "=", self.env.user.partner_id.id), ("state", "=", "needsAction"), ("event_id", "any", meeting)]

    def _row(self, invitation):
        meeting = invitation.event_id
        start = meeting.start_date if meeting.allday else meeting.start  # a whole day has no time
        return {"title": meeting.name, "text": self._join(self._day(start), "" if meeting.allday else self._time(start)), "day": str(self._day_of(start))}

    def _open(self, invitation):
        """What a tap on the row opens. Without this it's the record that waits, and here that is only the invitation."""
        return "calendar.event", invitation.event_id.id

    def _with_it(self, invitation):
        """What else the row shows. When the meeting moves, nobody says yes to the old time: the page asks them to look again."""
        return invitation.event_id

    def _buttons(self, invitation):
        return [{"name": "yes", "label": _("I'll be there"), "many": _("You said yes to %(count)s.")}, {"name": "no", "label": _("I can't"), "ask": "sure", "head": _("Say no?")}]

    def _do_yes(self, invitation, given):
        """The same method as the button in the calendar. A second value means: this can be undone."""
        invitation.do_accept()
        return _("You said yes: %s.", invitation.event_id.name), True

    def _undo_yes(self, invitation, before):
        invitation.state = "needsAction"

    def _do_no(self, invitation, given):
        invitation.do_decline()
        return _("You said no: %s.", invitation.event_id.name)
