"""A paper with its signatures, for the folder, for an inspector, or for whoever signed it. A page of its own that the browser prints or saves as
a PDF, so the server needs nothing for it that a small Odoo doesn't have."""
from odoo import http
from odoo.http import request


class PrintPaper(http.Controller):

    def _one(self, model, number):
        """Found with the rights of whoever asks, old versions too. What isn't theirs looks the same as what isn't there."""
        records = request.env[model].with_context(active_test=False)
        one = records.search([("id", "=", number)]) if records.has_access("read") else records.browse()
        if not one:
            raise request.not_found()
        return one

    @http.route("/staff_papers/print/<int:paper>", type="http", auth="user")
    def paper(self, paper):
        """For managers: the text, and everybody who was asked."""
        paper = self._one("staff.paper", paper)
        return request.render("staff_papers.print", paper._print_page(paper.sign_ids))

    @http.route("/staff_papers/copy/<int:sign>", type="http", auth="user")
    def copy(self, sign):
        """For everybody: what they have signed themselves, with nobody else on it."""
        sign = self._one("staff.paper.sign", sign)
        return request.render("staff_papers.print", sign.sudo().paper_id._print_page(sign, f"/web/content/staff.paper.sign/{sign.id}/file"))
