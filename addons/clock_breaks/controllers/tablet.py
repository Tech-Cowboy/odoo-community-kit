"""The break button on the tablet of "Clock in: Tablet at the Wall", if that is installed. The key of the tablet, the PIN and the workplace
are its own business, so all of that is asked there."""
from odoo import _, fields, http
from odoo.http import request


class BreakTablet(http.Controller):

    def _wall(self):
        if "clock.tablet" not in request.env:
            raise request.not_found()
        from odoo.addons.clock_in_tablet.controllers.tablet import Tablet  # noqa: PLC0415 - it isn't there without that package
        return Tablet()

    @http.route("/clock/tablet/breaks", type="jsonrpc", auth="public")
    def breaks(self):
        """Who is on a break, and which breaks there are. {} for a tablet that isn't set up."""
        wall = self._wall()
        people = wall._employees(wall._tablet())
        company, back = people.company_id, people._break_over_since()
        if not people:
            return {}
        return {
            "minutes": {"meal": company.break_meal_minutes, "rest": company.break_rest_minutes},
            "people": {person.id: {"kinds": person._break_kinds(), "back": person.id in back and fields.Datetime.to_string(back[person.id])} for person in people},
            "on": {person: {**on, "since": fields.Datetime.to_string(on["since"])} for person, on in people._breaks_now().items()},
        }

    @http.route("/clock/tablet/break", type="jsonrpc", auth="public")
    def press_break(self, person, want, pin=""):
        wall = self._wall()
        tablet, employee, right = wall._person(person, pin)
        if not right:
            return {"wrong": _("That PIN isn't right. Please try again.")}
        before = employee._breaks_now().get(employee.id)
        employee._break_press(want, {"mode": "kiosk", "clock_at": tablet.place_id})
        on = employee._breaks_now().get(employee.id) or before
        return {**wall._state(employee), "break_since": on and fields.Datetime.to_string(on["since"]), "break_minutes": on and on["minutes"], "now": fields.Datetime.to_string(fields.Datetime.now())}
