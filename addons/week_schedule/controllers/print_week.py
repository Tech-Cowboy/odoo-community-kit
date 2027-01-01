"""The week on paper, for the wall and for everybody without a phone. A page of its own that the browser prints, so the server needs nothing
for it that a small Odoo doesn't have. Whoever may see the schedule may print it, and sees on it what they see there."""
from odoo import fields, http
from odoo.http import request


class PrintWeek(http.Controller):

    @http.route("/week_schedule/print/<string:first>", type="http", auth="user")
    def print_week(self, first, companies=""):
        chosen = [int(number) for number in companies.split("-") if number.isdecimal()]
        allowed = [number for number in chosen if number in request.env.user.company_ids.ids] or request.env.company.ids
        try:
            day = fields.Date.to_date(first)
        except ValueError as error:
            raise request.not_found() from error
        week = request.env["week.schedule"].with_context(allowed_company_ids=allowed)
        return request.render("week_schedule.print", week._paper(day))
