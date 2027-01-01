"""A paper that people read and sign: safety rules, the handbook, an agreement.

It is written here or added as a PDF. From the first signature on, nothing in it changes any more. Whoever wants to change it makes a new version,
which everybody has to sign again. This is a record that somebody read and agreed. It is not a certified electronic signature."""
import hashlib

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_date, format_time, is_html_empty
from odoo.tools.mimetypes import guess_mimetype

FIXED = {"name", "version", "body", "file", "company_id"}  # what belongs to the text that people sign


class StaffPaper(models.Model):
    _name = "staff.paper"
    _description = "Paper"
    _order = "name, version desc"

    name = fields.Char("Title", required=True)
    active = fields.Boolean(default=True)
    version = fields.Integer(default=1, readonly=True, copy=False)
    previous_id = fields.Many2one("staff.paper", "Version before this", readonly=True, copy=False)
    company_id = fields.Many2one("res.company", required=True, readonly=True, default=lambda self: self.env.company)
    body = fields.Html("Text")
    file = fields.Binary("PDF")
    who = fields.Selection([("everybody", "Everybody"), ("some", "Some people")], "For", default="everybody", required=True)
    employee_ids = fields.Many2many("hr.employee", string="Who")
    sign_ids = fields.One2many("staff.paper.sign", "paper_id", "Signatures", readonly=True)

    asked = fields.Integer(compute="_compute_counts")
    signed = fields.Integer(compute="_compute_counts")
    missing = fields.Integer("Not signed yet", compute="_compute_counts")
    not_asked = fields.Integer("Not asked yet", compute="_compute_not_asked")
    fingerprint = fields.Char(compute="_compute_fingerprint", help="Made from the title, the version, the text and the file. The smallest change to one of them gives another one.")
    changed = fields.Boolean(compute="_compute_changed", help="A signature belongs to another text than the one that is here now.")

    @api.depends("sign_ids.state", "sign_ids.employee_id.active")
    def _compute_counts(self):
        for paper in self:
            signs = paper._origin.sudo().sign_ids
            paper.signed = len(signs.filtered(lambda sign: sign.state == "signed"))
            paper.missing = len(signs._missing())
            paper.asked = paper.signed + paper.missing

    @api.depends("who", "employee_ids", "sign_ids.employee_id")
    def _compute_not_asked(self):
        for paper in self:
            paper.not_asked = len(paper._people() - paper._origin.sudo().sign_ids.employee_id) if paper.active else 0

    @api.depends("name", "version", "body", "file")
    def _compute_fingerprint(self):
        for paper in self:
            parts = [(paper.name or "").encode(), str(paper.version).encode(), (paper.body or "").encode(), paper.file.content]
            paper.fingerprint = hashlib.sha256(b"\0".join(parts)).hexdigest()

    @api.depends("fingerprint", "sign_ids.fingerprint")
    def _compute_changed(self):
        for paper in self:
            paper.changed = any(sign.fingerprint != paper.fingerprint for sign in paper._origin.sudo().sign_ids if sign.state == "signed")

    @api.depends("name", "version")
    def _compute_display_name(self):
        for paper in self:
            paper.display_name = _("%(name)s (version %(version)s)", name=paper.name, version=paper.version) if paper.version > 1 else paper.name

    @api.constrains("file")
    def _check_file(self):
        if any(paper.file and guess_mimetype(paper.file.content) != "application/pdf" for paper in self):
            raise UserError(_("Only PDF files can be read right here. Please save it as a PDF first."))

    # ------------------------------------------------------------ what is signed stays
    def write(self, vals):
        """For everybody, also for code that runs with all rights. The file has a line of its own in ir.access.csv, because it is stored
        as an attachment, and attachments can be changed without coming through here."""
        if FIXED & set(vals) and any(paper.signed for paper in self):
            raise UserError(_("This paper has been signed, so it can't change any more. Make a new version instead."))
        done = super().write(vals)
        if vals.get("active") is False:  # put away: nobody has to sign it any more
            self.sudo().sign_ids.filtered(lambda sign: sign.state == "open").unlink()
        return done

    @api.ondelete(at_uninstall=False)
    def _keep_signed(self):
        if any(paper.signed for paper in self):
            raise UserError(_("A paper that has been signed can't be deleted. You can archive it instead."))

    # ------------------------------------------------------------ the buttons
    def _people(self):
        """Whom it is for right now. Somebody who starts next month is not asked by itself, but shows up as not asked yet."""
        self.ensure_one()
        if self.who == "some":
            return self.employee_ids.filtered("active")
        return self.env["hr.employee"].search([("company_id", "=", self.company_id.id)])

    def action_ask(self):
        """Ask everybody it is for, and later whoever is new. Nobody is asked twice."""
        self.ensure_one()
        self.check_access("write")
        if is_html_empty(self.body) and not self.file:
            raise UserError(_("This paper is still empty. Write the text, or add a PDF."))
        new = self._people() - self.sudo().sign_ids.employee_id
        if not new:
            raise UserError(_("There is nobody new to ask."))
        today = fields.Date.context_today(self)  # so that "Remind" doesn't write to them again on the same day
        for sign in self.env["staff.paper.sign"].sudo().create([{"paper_id": self.id, "employee_id": person.id, "reminded_on": today} for person in new]):
            sign._tell(sign.employee_id.user_id, "_say_sign")

    def action_remind(self):
        self.ensure_one()
        self.check_access("write")
        return self.sign_ids._missing().filtered(lambda sign: not sign.mine)._remind("_say_sign")

    def action_print(self):
        self.ensure_one()
        return {"type": "ir.actions.act_url", "url": f"/staff_papers/print/{self.id}", "target": "new"}

    def _print_page(self, signs, file=None):
        """What stands on paper: the text, and these signatures, with the time of whoever prints it."""
        self.ensure_one()

        def clock(moment):
            local = fields.Datetime.context_timestamp(self, moment)
            return f"{format_date(self.env, local.date(), date_format='long')}, {format_time(self.env, local.time(), time_format='short')}"

        signs = signs.sudo()
        done = signs.filtered(lambda sign: sign.state == "signed").sorted("signed_on")
        return {
            "language": (self.env.lang or "en_US").replace("_", "-"), "paper": self, "company": self.company_id.name,
            "text": not is_html_empty(self.body) and self.body, "file": self.file and (file or f"/web/content/staff.paper/{self.id}/file"),
            "done": [{"who": sign.employee_id.name, "name": sign.signed_name, "when": clock(sign.signed_on), "login": sign.signed_by_id.login,
                      "other": sign.fingerprint != self.fingerprint} for sign in done],
            "missing": signs._missing().employee_id.sorted("name").mapped("name"), "changed": any(sign.fingerprint != self.fingerprint for sign in done),
            "clock": str(self.env.tz), "now": clock(fields.Datetime.now()), "printed_by": self.env.user.name}

    def action_new_version(self):
        """The next version starts as a copy. The one before is put away with its signatures, and nobody has to sign that one any more."""
        self.ensure_one()
        self.check_access("write")
        new = self.copy({"name": self.name, "version": self.version + 1, "previous_id": self.id, "file": self.file})
        self.active = False
        return {"type": "ir.actions.act_window", "res_model": self._name, "res_id": new.id, "views": [(False, "form")]}
