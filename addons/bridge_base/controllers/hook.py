from odoo import http
from odoo.http import request

from odoo.addons.staff_bridge.controllers.hook import Hook


class KitHook(Hook):

    @http.route()
    def hook(self, secret):
        """The same address for everything. Enterprise says which record of which model was saved; what it is now, we read ourselves."""
        answer = super().hook(secret)
        if answer.status_code != 200:
            return answer
        message, jobs = request.get_json_data(), request.env["staff.bridge.job"].sudo()
        number = message.get("_id") if isinstance(message, dict) else None
        kinds = jobs._hook_jobs(message.get("_model")) if type(number) is int and number > 0 else []
        for kind in kinds:
            jobs._add_work("in", kind, number)
        return request.make_json_response({"status": "in the queue"}) if kinds else answer
