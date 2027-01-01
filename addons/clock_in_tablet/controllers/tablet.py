"""The page of the tablet, and what it asks. All of it needs the key that the tablet got when a manager set it up."""
from datetime import timedelta
from hmac import compare_digest

from odoo import _, fields, http
from odoo.addons.clock_in_place.models.attendance import clock_time
from odoo.exceptions import UserError
from odoo.http import request
from odoo.http.session import logout
from odoo.tools import py_to_js_locale

COOKIE = "clock_tablet"


class Tablet(http.Controller):

    def _tablet(self):
        return request.env["clock.tablet"]._by_key(request.cookies.get(COOKIE))

    def _remember(self, response, key):
        """Out of reach for scripts, and only sent to this Odoo. Browsers keep a cookie for 400 days at most, so each visit renews it."""
        response.set_cookie(COOKIE, key, max_age=400 * 86400, httponly=True, samesite="Lax", secure=request.httprequest.scheme == "https")
        return response

    @http.route("/clock/tablet/start", type="http", auth="user")
    def start(self, key=""):
        """The key in the address was good for this one time: the tablet gets a new one, which nobody sees."""
        tablet = request.env["clock.tablet"]._by_key(key)
        if tablet:
            key = tablet._new_key()
            logout(request.session, keep_db=True)
        response = request.redirect("/clock/tablet")
        return self._remember(response, key) if tablet else response

    @http.route("/clock/tablet", type="http", auth="public")
    def page(self):
        tablet = self._tablet()
        company = tablet.company_id or request.env.company.sudo()
        info = {
            "ready": bool(tablet), "company": company.name, "place": tablet.place_id.name or "", "tz": tablet.place_id.tz or "UTC",
            "lang": py_to_js_locale(company.partner_id.lang or "en_US"), "stay": company.attendance_kiosk_delay or 10,
        }
        response = request.render("clock_in_tablet.page", {"info": info})
        return self._remember(response, request.cookies[COOKIE]) if tablet else response

    @http.route("/clock/tablet/picture/<int:person>", type="http", auth="public")
    def picture(self, person, v=None):
        """"v" only changes with the picture, so that browsers fetch a new one."""
        employee = self._employees(self._tablet(), ("id", "=", person))
        if not employee:
            raise request.not_found()
        picture = request.env["ir.binary"].sudo()._get_image_stream_from(employee, "avatar_256")
        picture.public = False  # this tablet may keep it for a day, but nothing on the way between it and this Odoo
        return picture.get_response(max_age=86400)

    # ------------------------------------------------------------ what the page asks
    def _employees(self, tablet, *only):
        """Everybody who works for the company of this tablet. Without a tablet, nobody."""
        Employees = request.env["hr.employee"].sudo()
        return Employees.search([("company_id", "=", tablet.company_id.id), *only], order="name, id") if tablet else Employees

    def _state(self, employee):
        since = employee.attendance_state == "checked_in" and employee.last_check_in
        return {"id": employee.id, "name": employee.name, "since": since and fields.Datetime.to_string(since), "pin": bool(employee.pin),
                "picture": f"/clock/tablet/picture/{employee.id}?v={int(employee.write_date.timestamp())}"}

    @http.route("/clock/tablet/people", type="jsonrpc", auth="public")
    def people(self):
        tablet, now = self._tablet(), fields.Datetime.now()
        if not tablet:
            return {"gone": True}
        if not tablet.seen or tablet.seen < now - timedelta(minutes=5):
            tablet.seen = now
        return {"now": fields.Datetime.to_string(now), "people": [self._state(employee) for employee in self._employees(tablet)]}

    def _person(self, number, pin):
        """Who pressed. With a PIN if they have one, or if Odoo's setting wants one from everybody."""
        tablet = self._tablet()
        employee = self._employees(tablet, ("id", "=", number))
        if not employee:
            raise UserError(_("Please try again. If that doesn't help, tell a manager."))
        if not employee.pin and tablet.company_id.attendance_kiosk_use_pin:
            raise UserError(_("You don't have a PIN yet. Please ask a manager for one."))
        if not employee.pin or not pin:
            return tablet, employee, not employee.pin
        right = isinstance(pin, str) and compare_digest(employee.pin.encode(), pin.encode())
        return tablet, employee, not request.env["clock.tablet.wrong"]._try(tablet, employee, right) and right

    def _wrong(self, employee):
        """What somebody reads after a PIN that didn't count."""
        found = request.env["clock.tablet.wrong"].sudo().search([("employee_id", "=", employee.id)])
        if not found.waits:
            return {"wrong": _("That PIN isn't right. Please try again.")}
        again = clock_time(request.env, found.until + timedelta(minutes=1), found.tablet_id.place_id.tz or "UTC")
        return {"wrong": _("Too many wrong PINs. Please try again at %s, or ask a manager.", again)}

    @http.route("/clock/tablet/press", type="jsonrpc", auth="public")
    def press(self, person, want, pin=""):
        """"want" is what the button said. If the answer to an earlier press got lost on the way, the second one doesn't undo the first."""
        tablet, employee, right = self._person(person, pin)
        if not right:
            return self._wrong(employee)
        if want == ("out" if employee.attendance_state == "checked_in" else "in"):
            employee._attendance_action_change({"mode": "kiosk", "clock_at": tablet.place_id})
        return {**self._state(employee), **employee._clock_today(tablet.place_id), "news": employee._said_news(tablet.place_id.tz)}

    @http.route("/clock/tablet/left", type="jsonrpc", auth="public")
    def left(self, person, left, pin=""):
        """Forgot to clock out: when they really left. A manager agrees, then it counts."""
        _tablet, employee, right = self._person(person, pin)
        if not right:
            return self._wrong(employee)
        if employee.attendance_state == "checked_in":
            employee._clock_say(employee.last_check_in, left, _("Said at the tablet"))
        who = employee._who_agrees()
        return {**self._state(employee), "manager": who.name.split(" ")[0] if len(who) == 1 else ""}
