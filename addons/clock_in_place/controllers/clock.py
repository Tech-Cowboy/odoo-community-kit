"""Odoo's clocks, with one thing more: how sure the phone is of where it is.

What the browser says goes to the check in models/employee.py, and is forgotten after that."""
from odoo import http
from odoo.addons.hr_attendance.controllers.main import HrAttendance
from odoo.http import request


class Clock(HrAttendance):

    @staticmethod
    def _get_geoip_response(mode, latitude=False, longitude=False, device_tracking_enabled=True):
        answer = HrAttendance._get_geoip_response(mode, latitude, longitude, device_tracking_enabled)
        return {**answer, "clock_spot": {"latitude": latitude, "longitude": longitude, "accuracy": request.params.get("accuracy")}}

    @staticmethod
    def _get_user_attendance_data(employee, *args, **options):
        """The menu at the top asks for this each time it opens, so it knows whether the phone has to look for itself."""
        answer = HrAttendance._get_user_attendance_data(employee, *args, **options)
        if employee and answer:
            answer.update(clock_asks=not employee._clock_free(), clock_words=employee.last_attendance_id[
                "in_words" if employee.attendance_state == "checked_in" else "out_words"])
        return answer

    @http.route()
    def systray_attendance(self, latitude=False, longitude=False, check_in_image=None, accuracy=False, want=False):
        """"want" is what the button said. If the answer to an earlier press got lost on the way, the second one doesn't undo the first."""
        employee = request.env.user.with_company(self._get_active_company(request)).employee_id
        if want and employee and want != ("out" if employee.attendance_state == "checked_in" else "in"):
            return self._get_user_attendance_data(employee, include_attendance_details=True)
        return super().systray_attendance(latitude=latitude, longitude=longitude, check_in_image=check_in_image)

    @http.route()
    def scan_barcode(self, token, barcode, latitude=False, longitude=False, check_in_image=None, accuracy=False):
        return super().scan_barcode(token, barcode, latitude=latitude, longitude=longitude, check_in_image=check_in_image)

    @http.route()
    def manual_selection(self, token, employee_id, pin_code, latitude=False, longitude=False, check_in_image=None, accuracy=False):
        return super().manual_selection(token, employee_id, pin_code, latitude=latitude, longitude=longitude, check_in_image=check_in_image)
