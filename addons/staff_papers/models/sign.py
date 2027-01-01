from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import remove_accents


class StaffPaperSign(models.Model):
    """One paper for one person. Made when somebody is asked, and complete when they have signed. Nobody can change it by hand, managers neither."""
    _name = "staff.paper.sign"
    _inherit = "staff.own"
    _description = "Paper to sign"
    _order = "state, id desc"  # what is still open comes first

    paper_id = fields.Many2one("staff.paper", "Paper", required=True, readonly=True, ondelete="cascade", index=True)
    state = fields.Selection([("open", "Not signed yet"), ("signed", "Signed")], default="open", required=True, readonly=True)
    status = fields.Char(compute="_compute_status")
    signed_name = fields.Char("Your full name", copy=False)
    signed_on = fields.Datetime("Signed on", readonly=True, copy=False)
    signed_by_id = fields.Many2one("res.users", "Signed in as", readonly=True, copy=False)
    fingerprint = fields.Char("Fingerprint of the text", readonly=True, copy=False)

    # The paper itself. Staff need no rights on papers for that, so they can't look up the ones they were not asked to sign.
    name = fields.Char(related="paper_id.name")
    version = fields.Integer(related="paper_id.version")
    body = fields.Html(related="paper_id.body")
    file = fields.Binary(related="paper_id.file")
    paper_fingerprint = fields.Char(related="paper_id.fingerprint")
    changed = fields.Boolean(compute="_compute_changed", help="What is here now is not what this person has signed.")

    _once = models.Constraint("UNIQUE (paper_id, employee_id)", "Everybody signs a paper once.")

    @api.depends("paper_id.display_name")
    def _compute_display_name(self):
        for sign in self:
            sign.display_name = sign._stored().paper_id.display_name

    @api.depends("state", "has_login")
    def _compute_status(self):
        for sign in self:
            sign.status = _("Signed") if sign.state == "signed" else _("Not signed yet") if sign.has_login else _("Has no login yet")

    @api.depends("state", "fingerprint", "paper_id.fingerprint")
    def _compute_changed(self):
        for sign in self:
            stored = sign._stored()
            sign.changed = stored.state == "signed" and stored.fingerprint != stored.paper_id.fingerprint

    def _missing(self):
        """Who still has to sign. Somebody who left doesn't count any more."""
        return self.filtered(lambda sign: sign.state == "open" and sign.sudo().employee_id.active)

    def _may_change(self):
        return {"signed_name"}

    def write(self, vals):
        """Typing the name is all that anybody can change here, and typing it is not signing yet. The button is. After that nobody changes it,
        code that runs with all rights neither."""
        if any(sign.state == "signed" for sign in self) or not self.env.su and (set(vals) - self._may_change() or not all(sign.mine for sign in self)):
            raise AccessError(_("Nobody can change a signature."))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _keep_signed(self):
        if any(sign.state == "signed" for sign in self):
            raise UserError(_("Signatures are kept."))

    def action_sign(self):
        self.ensure_one()
        if not self.mine:
            raise AccessError(_("Only they can sign this."))
        if self.state == "signed":
            return
        paper, name = self.sudo().paper_id, self.employee_id.name
        # The button sends along the fingerprint of what is on the screen. Somebody may have changed the text since it was opened.
        if self.env.context.get("read_fingerprint") != paper.fingerprint:
            raise UserError(_("This paper was changed while you had it open. Please reload the page and read it again before you sign."))
        if self._plain(self.signed_name) != self._plain(name):
            raise UserError(_("Please type your full name the way it is written here: %s", name))
        self.sudo().write({"state": "signed", "signed_name": " ".join(self.signed_name.split()), "signed_on": fields.Datetime.now(),
                           "signed_by_id": self.env.uid, "fingerprint": paper.fingerprint})

    def action_print(self):
        """Their own copy."""
        self.ensure_one()
        return {"type": "ir.actions.act_url", "url": f"/staff_papers/copy/{self.id}", "target": "new"}

    @api.model
    def _plain(self, name):
        """Capitals, accents and extra spaces don't matter."""
        return " ".join(remove_accents(name or "").casefold().split())

    def _say_sign(self):
        return (_("Please read and sign: %s", self.name),
                _("%(who)s asks you to read and sign “%(what)s”. Open it, read it, and type your full name below it.", who=self.env.user.name, what=self.name), _("Read it"))
