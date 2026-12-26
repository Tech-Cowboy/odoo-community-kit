from odoo import _, api, fields, models
from odoo.exceptions import AccessError

MANAGERS = "hr.group_hr_user"  # Employees: "Officer: Manage all employees" and everybody above


class StaffOwn(models.AbstractModel):
    """A record that belongs to one person. That person and the managers may see it, nobody else.

    Who may read and change what is in security/ir.access.csv of each package, so that it holds everywhere: on the screen, in exports,
    for attachments and over the API. The code only adds what a line in that file can't say, like "only these fields"."""
    _name = "staff.own"
    _description = "About one person"

    employee_id = fields.Many2one("hr.employee", "Name", required=True, index=True, ondelete="restrict")
    mine = fields.Boolean("About me", compute="_compute_mine")
    has_login = fields.Boolean("Has a login", compute="_compute_has_login")
    reminded_on = fields.Date("Last reminder", readonly=True, copy=False)

    @api.depends("employee_id")
    @api.depends_context("uid")
    def _compute_mine(self):
        for one in self:
            one.mine = one.sudo().employee_id.user_id == self.env.user

    @api.depends("employee_id")
    def _compute_has_login(self):
        for one in self:
            one.has_login = bool(one.sudo().employee_id.user_id.active)

    # ------------------------------------------------------------ who does it
    @api.model
    def _is_manager(self):
        return self.env.user.has_group(MANAGERS)

    def _only_managers(self):
        """For the buttons of managers. Nobody does this for themselves, whatever rights they have."""
        self.check_access("read")  # first, because what was looked up with all rights below would be readable afterwards
        if not self._is_manager():
            raise AccessError(_("Only managers can do that."))
        if any(one.mine for one in self):
            raise AccessError(_("This one is about you. Somebody else has to do that."))

    @api.model
    def _managers(self):
        """Everybody who is told that something waits, except whoever is doing it."""
        return self.env.ref(MANAGERS).sudo().all_user_ids.filtered(lambda user: user.active and self.env.company in user.company_ids) - self.env.user

    # ------------------------------------------------------------ messages
    def _tell(self, users, say):
        """One message for each of them, by email or inside Odoo, as they chose in their own preferences. Never to whoever pressed the button.
        `say` is the name of the method that writes it: it returns subject, text and button, in the language of whoever reads it."""
        self.ensure_one()
        for user in users.sudo().filtered("active") - self.env.user:
            mine = self.with_context(lang=user.lang)
            subject, text, button = getattr(mine, say)()
            url = f"{self.get_base_url()}/mail/view?model={self._name}&res_id={self.id}"
            mine.env["mail.thread"].sudo().message_notify(
                model=self._name, res_id=self.id, partner_ids=user.partner_id.ids, subject=subject, force_send=False,
                body=mine.env["ir.qweb"].sudo()._render("staff_own.message", {"text": text, "button": button, "url": url}),
                email_layout_xmlid="mail.mail_notification_light")
        # Emails go out in the background, so a slow mail server keeps nobody waiting.
        self.env.ref("mail.ir_cron_mail_scheduler_action").sudo()._trigger()

    def _remind(self, say):
        """A button for managers. Everybody gets one reminder a day at most, however often it is pressed."""
        today = fields.Date.context_today(self)
        late = self.filtered(lambda one: one.has_login and one.reminded_on != today)
        for one in late:
            one._tell(one.sudo().employee_id.user_id, say)
        late.sudo().reminded_on = today
        text = _("Everybody who is missing got a message today already.") if not late else \
            _("Reminded %s.", late.employee_id.name) if len(late) == 1 else _("Reminded %s people.", len(late))
        return {"type": "ir.actions.client", "tag": "display_notification", "params": {"type": "success" if late else "info", "message": text}}
