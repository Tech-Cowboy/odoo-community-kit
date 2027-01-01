"""The break button in Odoo's menu for clocking in and out."""
from odoo import _, http
from odoo.addons.hr_attendance.controllers.main import HrAttendance
from odoo.exceptions import UserError
from odoo.http import request


class BreakClock(HrAttendance):

    def _me(self):
        return request.env.user.with_company(self._get_active_company(request)).employee_id

    def _add_breaks(self, answer):
        """What the menu needs for our buttons. It asks each time it opens, and gets the same back after each press."""
        me = self._me()
        return {**answer, "breaks": me._break_state()} if me and answer else answer

    @http.route()
    def user_attendance_data(self):
        return self._add_breaks(super().user_attendance_data())

    @http.route()
    def systray_attendance(self, latitude=False, longitude=False, check_in_image=None, **more):
        """"more" is what other packages send along, like "Clock in at Work"."""
        return self._add_breaks(super().systray_attendance(latitude=latitude, longitude=longitude, check_in_image=check_in_image, **more))

    @http.route("/clock_breaks/press", type="jsonrpc", auth="user")
    def press_break(self, want, latitude=False, longitude=False, accuracy=False, check_in_image=None):
        """"accuracy" is for "Clock in at Work", which wants to know how sure the phone is of where it is, and takes it from the request. The
        picture is for Odoo's own "Take Pictures on Check-In": whoever comes back from a meal break clocks in."""
        me = self._me()
        if not me:
            raise UserError(_("Your login isn't linked to an employee. Please ask a manager."))
        told = self._get_geoip_response("systray", latitude=latitude, longitude=longitude, device_tracking_enabled=me.company_id.attendance_device_tracking)
        before = me._breaks_now().get(me.id)
        said = me._break_press(want, told, self._get_validated_check_in_image_and_type(check_in_image, me.company_id.attendance_capture_check_in))
        return {**self._add_breaks(self._get_user_attendance_data(me, include_attendance_details=True)), "notification": said,
                "break_over": bool(before) and not me._breaks_now().get(me.id)}  # the page can be old: only what has ended now took as long as it says
