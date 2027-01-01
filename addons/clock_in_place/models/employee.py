"""Who may clock in where, and the check itself.

Every clock of Odoo ends up in _attendance_action_change(): the button at the top of the screen, Odoo's kiosk, and the tablet of
clock_in_tablet. The check is there, so there is no way around it."""
from datetime import timedelta
from math import isfinite

from odoo import _, fields, models
from odoo.exceptions import UserError

LONGEST = 16  # hours that somebody can say at once
BACK = 31  # days


class NotHere(UserError):
    """Not clocked in or out. The page explains what to do, depending on "why"."""

    def __init__(self, message, why, **more):
        super().__init__(message)
        self.context = {"clock_why": why, **more}


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    clock_anywhere = fields.Boolean("May clock in anywhere", groups="hr.group_hr_user", tracking=True)
    clock_anywhere_on = fields.Date("Anywhere, on this day only", groups="hr.group_hr_user", tracking=True)

    # ------------------------------------------------------------ does it count from here?
    def _clock_free(self):
        """Why nobody asks where this person is, for what they do next. Empty if they have to be at work."""
        self.ensure_one()
        me, places = self.sudo(), self.sudo().company_id.clock_place_ids
        if not me.company_id.clock_at_work or not places:
            return "off"
        going = me.attendance_state == "checked_in"
        days = {places[0]._local(moment).date() for moment in (fields.Datetime.now(), going and me.last_check_in) if moment}
        if me.clock_anywhere or me.clock_anywhere_on in days:
            return "anywhere"
        return "unasked" if going and not me.company_id.clock_out_too else ""

    def _clock_check(self, spot):
        """Is this phone at work? Returns what is kept of it: which workplace and how far away, never the position. Or raises NotHere."""
        numbers = [spot.get(name) for name in ("latitude", "longitude", "accuracy")]
        if not all(type(number) in (int, float) and isfinite(number) for number in numbers):
            raise NotHere(_("Clocking in and out only works at work, so this device has to say where it is."), "unknown")
        latitude, longitude, accuracy = numbers
        answer, place, meters = self.sudo().company_id.clock_place_ids._judge(latitude, longitude, abs(accuracy))
        if answer == "away":
            far = place._in_words(meters)
            raise NotHere(_("This device is about %(far)s from %(place)s. Clocking in and out only works there.", far=far, place=place.name),
                          "away", clock_far=far, clock_place=place.name)
        if answer == "rough":
            sure = place._in_words(accuracy)
            raise NotHere(_("This device only knows roughly where it is, give or take %s.", sure), "rough", clock_sure=sure)
        return {"where": "here", "place_id": place.id, "meters": round(meters)}

    def _attendance_action_change(self, geo_information=None, check_in_image_data=None):
        """clock_spot is what the browser says. clock_at is a workplace that is known without asking: the tablet hangs there."""
        told = dict(geo_information or {})
        spot, at = told.pop("clock_spot", {}), told.pop("clock_at", None)
        free = self._clock_free()
        if at:
            told.update(where="here", place_id=at.id)
        elif free:
            told.update({"where": free} if free != "off" else {})
        else:
            told.update(self._clock_check(spot))
        return super()._attendance_action_change(told, check_in_image_data)

    # ------------------------------------------------------------ forgot the clock
    def _clock_say(self, came, left, note):
        """When somebody really came or left. It waits as a draft until a manager agrees, which in Odoo is the button "Validate". As long as
        nobody agreed, and also after "Refuse", people can say it again: the new times take the place of the old ones."""
        self.ensure_one()
        Hours, now = self.env["hr.attendance"].sudo(), fields.Datetime.now()
        came, left, note = fields.Datetime.to_datetime(came), fields.Datetime.to_datetime(left or None), (note or "").strip()[:200]
        hours = Hours.search([("employee_id", "=", self.id), ("check_out", "=", False)], limit=1)
        if hours and left and left <= hours.check_in:
            hours = Hours  # an earlier day that is missing, not the one that is going on
        if not came or not left and not hours:
            raise UserError(_("Please say when you came and when you left. If you are at work now, clock in first."))
        if left and left <= came:
            raise UserError(_("The end has to be after the start."))
        if max(came, left or came) > now + timedelta(minutes=5):
            raise UserError(_("That is still to come. Say it when it is over."))
        if (left or now) - came > timedelta(hours=LONGEST):
            raise UserError(_("That is more than %s hours. Please check the day and the times.", LONGEST))
        if came < now - timedelta(days=BACK):
            raise UserError(_("That is more than a month ago. Please talk to your manager."))
        left = left and min(left, now)
        hours = hours or Hours.search([("employee_id", "=", self.id), ("said", "=", True), ("state", "!=", "validated"),
                                       ("check_in", "<", left), ("check_out", ">", came)], limit=1)
        values = {}
        for side, moment, known in (("in", came, hours.check_in), ("out", left, hours.check_out)):
            # People say it without seconds. If the clock has the same minute, it stays as the clock has it, with the place.
            if moment and (not known or moment.replace(second=0) != known.replace(second=0, microsecond=0)):
                values.update({f"check_{side}": moment, f"{side}_mode": "manual"})
        if not values and not hours.said:
            raise UserError(_("Those are the times that the clock has already."))
        if not values and hours.state == "draft" and note == (hours.said_note or ""):
            return hours  # sent twice, because the first answer got lost. The manager knows already
        values.update(said=True, said_note=note, state="draft", said_by_id=False, said_told=False)
        if hours:
            # A manager had agreed first and refused later: Odoo has cut off the overtime by then, and does that again for the new times.
            hours._cut_off().filtered(lambda part: part.state != "validated").with_context(skip_time_rules=True).unlink()
            hours.write(values)
        else:
            hours = Hours.create({**values, "employee_id": self.id})
        hours._tell_manager()
        self._notify_employee_presence_status()
        return hours

    def _clock_tz(self):
        """Not the company's: that one is UTC in a new Odoo."""
        return self.sudo().company_id.clock_place_ids[:1].tz or self.env.user.tz or self.sudo().tz

    def _said_news(self, tz=None):
        """What managers answered since this person was here the last time. It is told once, and for ten minutes more: an answer can get lost on
        the way to the tablet, and then they press again."""
        now = fields.Datetime.now()
        answered = self.env["hr.attendance"].sudo().search([
            ("employee_id", "=", self.id), ("said", "=", True), ("said_by_id", "!=", False), ("state", "in", ("validated", "refused")), ("check_out", "!=", False),
            "|", ("said_told", "=", False), ("said_told", ">", now - timedelta(minutes=10))], order="check_in")
        answered.filtered(lambda hours: not hours.said_told).said_told = now
        return [{"yes": hours.state == "validated", "who": hours.said_by_id.name.split(" ")[0], "when": hours._said_when(tz)} for hours in answered]

    def _who_agrees(self):
        """Who can really press "Validate" for this person: the approver. Odoo leaves that one empty until somebody sets it, and being the
        manager on the employee's page is no right by itself. So without an approver it's up to those who may validate everybody's hours."""
        me = self.sudo()
        people = self.env.ref("hr_attendance.group_hr_attendance_user").sudo().all_user_ids.filtered(lambda user: user.active and me.company_id in user.company_ids)
        return me.attendance_manager_id.filtered("active") or people & me.parent_id.user_id or people
