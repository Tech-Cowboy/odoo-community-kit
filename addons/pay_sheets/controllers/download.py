import csv
import io
from datetime import timedelta

from odoo import _, http
from odoo.http import request
from odoo.http.stream import content_disposition
from odoo.tools import format_date


class PaySheetDownload(http.Controller):
    @http.route("/pay-sheet/<int:number>.csv", type="http", auth="user", sitemap=False)
    def download(self, number):
        """One row per person: the totals, then the hours of every day. For whoever runs payroll."""
        sheet = request.env["pay.sheet"].browse(number)
        if not sheet.has_access("read") or not sheet.exists():
            raise request.not_found()
        kinds = sorted({kind for line in sheet.line_ids for kind in line.kinds or {}})
        california = sheet.rule == "california"
        days = [sheet.first + timedelta(days=one) for one in range((sheet.last - sheet.first).days + 1)]
        # A name that begins like a formula must not become one in a spreadsheet.
        plain = lambda text: f"'{text}" if text and text[0] in "=+-@\t\r" else text or ""
        hours = lambda minutes: f"{minutes / 60:.2f}"
        points = {}
        for issue in sheet._issues_in_words():
            points.setdefault(issue["employee"], []).append(f"{issue['day']}: {issue['text']}")
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow([
            _("Name"), _("Email"), _("First day"), _("Last day"), _("Regular"), _("Overtime"), _("Double time"), *map(plain, kinds),
            *([_("Days with a missed or late meal break")] if california else []), _("To look at"),
            *(format_date(request.env, day, date_format="EEE MM/dd") for day in days)])
        for line in sheet.line_ids.sorted(lambda one: one.employee_id.sudo().name.lower()):
            person = line.employee_id.sudo()
            writer.writerow([
                plain(person.name), plain(person.work_email), sheet.first, sheet.last, *map(hours, line._minutes()[:3]),
                *(hours((line.kinds or {}).get(kind, 0)) for kind in kinds), *([line.premiums] if california else []),
                plain("; ".join(points.get(person.id, []))), *(hours(sum((line.days or {}).get(str(day), [0])[:3])) for day in days)])
        name = f"Pay sheet {sheet.first} to {sheet.last}{'' if sheet.state == 'approved' else ' (not approved)'}.csv"
        return request.make_response("\ufeff" + out.getvalue(), headers=[
            ("Content-Type", "text/csv; charset=utf-8"), ("Content-Disposition", content_disposition(name))])
