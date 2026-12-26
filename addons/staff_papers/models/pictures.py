"""Pictures in the text of a paper. One that is kept somewhere else could be another one tomorrow, and the fingerprint of the text would still
be the same. Pictures that are stored inside of the text are a part of it, and stay."""
import re

from lxml import html

from odoo import _, api, models
from odoo.exceptions import UserError

ELSEWHERE = re.compile(r"""url\(\s*["']?(?!data:)""", re.IGNORECASE)


class StaffPaper(models.Model):
    _inherit = "staff.paper"

    @api.constrains("body")
    def _check_pictures(self):
        """Also when the text changes after somebody was asked. A draft can be saved with it, so that nobody loses what they wrote."""
        self.filtered(lambda paper: paper.sudo().sign_ids)._refuse_pictures()

    def action_ask(self):
        self._refuse_pictures()
        return super().action_ask()

    def _refuse_pictures(self):
        for paper in self.filtered("body"):
            parts = [part for element in html.fragment_fromstring(paper.body, create_parent="div").iter() for part in element.items()]
            if any(name in ("src", "srcset", "poster", "background") and not value.lower().startswith("data:") or ELSEWHERE.search(value) for name, value in parts):
                raise UserError(_("There is a picture in the text that is kept somewhere else, so it could change after somebody has signed. Take it out, or add the paper as a PDF."))
