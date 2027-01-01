"""The page where somebody says yes to notices as texts, or no. A phone number in the employee file is no yes."""
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class StaffNoticeTexts(models.TransientModel):
    _name = "staff.notice.texts"
    _inherit = "staff.notice.reach"
    _description = "Notices as Texts"

    employee_id = fields.Many2one("hr.employee", readonly=True)
    number = fields.Char("Cell phone")
    shown = fields.Char("The number they were asked about", readonly=True)
    on = fields.Boolean(readonly=True)
    mine = fields.Boolean(readonly=True)
    who = fields.Char(readonly=True)
    company = fields.Char(readonly=True)
    mode = fields.Selection([("off", "No texts"), ("practice", "Practice"), ("on", "Send texts")], readonly=True)

    def _compute_display_name(self):
        self.display_name = _("Notices as texts")

    @api.model
    def _may(self, person):
        """Everybody for themselves. A manager only for people without a login that works: whoever has one can say it on their own."""
        person = person.sudo()
        if person and person.user_id == self.env.user:
            return person
        if person and not self._login_of(person) and self.env.user.has_group("hr.group_hr_user") and person.with_user(self.env.user).has_access("write"):
            return person
        raise AccessError(_("They have a login, so only they can say yes to texts: under Notices > Notices as texts."))

    @api.model
    def _page(self, person):
        person = self._may(person)
        page = self.sudo().create({
            "employee_id": person.id, "number": person._phone_format(number=person.notice_number, force_format="INTERNATIONAL") or person.mobile_phone or person.work_phone,
            "on": bool(self._number_of(person)), "mine": person.user_id == self.env.user, "who": person.name, "company": person.company_id.name, "mode": person.company_id.notice_texts,
        })
        return page._open()

    def _open(self):
        return {"type": "ir.actions.act_window", "name": _("Notices as texts"), "res_model": self._name, "res_id": self.id, "views": [(False, "form")], "target": "new"}

    @api.model
    def action_mine(self):
        me = self.env.user.sudo().employee_id
        if not me:
            raise UserError(_("Your login doesn't belong to an employee yet. Please ask your manager."))
        return self._page(me)

    def _number(self, person):
        number = person._phone_format(number=self.number, force_format="E164") if self.number else False
        if not number:
            raise UserError(_("That is not a complete phone number. In the US it has ten digits, with the area code."))
        if self.env["phone.blacklist"].sudo().search_count([("number", "=", number)], limit=1):
            raise UserError(_("This number is on Odoo's list of those who don't want texts. Please ask your administrator to take it off first."))
        return number

    def action_yes(self):
        """Nothing is saved yet. Nobody checks with a code whose phone it is, and with one wrong digit a stranger would get the texts, with a
        link that confirms as this person. So the number is shown once more, large and in groups."""
        self.ensure_one()
        person = self._may(self.employee_id)
        self.sudo().shown = person._phone_format(number=self._number(person), force_format="INTERNATIONAL")
        return self._open()

    def action_wrong(self):
        self.ensure_one()
        self.sudo().shown = False
        return self._open()

    def action_right(self):
        """"Yes, this is my phone". Only for the number that was shown."""
        self.ensure_one()
        person = self._may(self.employee_id)
        number = self._number(person)
        if not self.shown or self.shown != person._phone_format(number=number, force_format="INTERNATIONAL"):
            return self.action_yes()
        person.write({"notice_number": number, "notice_yes_on": fields.Datetime.now(), "notice_yes_by_id": self.env.uid})
        return self._said(_("Saved. Notices also come as a text to %s.", self.shown))

    def action_no(self):
        self.ensure_one()
        self._may(self.employee_id)._no_more_texts()
        return self._said(_("Saved. No more notices as texts."))

    def _said(self, message):
        return {"type": "ir.actions.client", "tag": "display_notification", "params": {
            "type": "success", "message": message, "next": {"type": "ir.actions.act_window_close"}}}
