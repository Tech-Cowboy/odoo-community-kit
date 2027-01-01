from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain

YES = ("notice_number", "notice_yes_on", "notice_yes_by_id")


class Employee(models.Model):
    _inherit = "hr.employee"

    notice_number = fields.Char("Notices as texts go to", copy=False, readonly=True, groups="hr.group_hr_user")
    notice_yes_on = fields.Datetime("Said yes to texts", copy=False, readonly=True, groups="hr.group_hr_user")
    notice_yes_by_id = fields.Many2one("res.users", "Written down by", copy=False, readonly=True, groups="hr.group_hr_user", ondelete="set null")
    # What the page of an employee shows depends on these two
    notice_login = fields.Boolean("Has a login that works", compute="_compute_notice", groups="hr.group_hr_user")
    notice_yes = fields.Boolean("Gets notices as texts", compute="_compute_notice", groups="hr.group_hr_user")

    @api.depends("user_id.active", "user_id.share", *YES)
    def _compute_notice(self):
        reach = self.env["staff.notice.reach"]
        for person in self:
            person.notice_login, person.notice_yes = bool(reach._login_of(person)), bool(reach._number_of(person))

    @api.model_create_multi
    def create(self, vals_list):
        self._only_a_real_yes([*vals_list, {name: self.env.context.get(f"default_{name}") for name in YES}])
        people = super().create(vals_list)
        self._look_for_new_people()
        return people

    def write(self, vals):
        self._only_a_real_yes([vals])
        if "notice_number" in vals and not vals.get("notice_yes_on"):  # a yes is for one phone. For another one it has to be said again
            if any(person.notice_number != vals["notice_number"] for person in self.sudo()):
                vals = {**vals, **dict.fromkeys(YES, False)}
        done = super().write(vals)
        if {"active", "department_id", "company_id"} & set(vals):
            self._look_for_new_people()
        return done

    def _only_a_real_yes(self, vals_list):
        """A yes to texts comes from the person. The page "Notices as texts" writes it down as the system, and nothing else can."""
        if not self.env.su and any(vals.get(name) for vals in vals_list for name in YES):
            raise UserError(_("A yes to texts is only written down under Notices > Notices as texts."))

    def _look_for_new_people(self):
        """Somebody new gets the notices that still count."""
        notices = self.env["staff.notice"].sudo()
        if notices.search_count(notices._running(), limit=1):
            notices._wake()

    def _no_more_texts(self):
        self.sudo().write(dict.fromkeys(YES, False))

    def _other_login(self):
        """Another login can be another person. So a yes to texts has to be said again. And whoever gets a login confirms the notices that
        still run once more: otherwise a manager could put her own login behind somebody's file, confirm for them, and put theirs back. What
        is over stays as it was, because nobody could be asked again."""
        self.filtered("notice_yes_on")._no_more_texts()
        readers = self.env["staff.notice.reader"].sudo()
        running = Domain("notice_id", "any", self.env["staff.notice"].sudo()._running())
        readers.search(running & Domain("current", "=", True) & Domain("read_on", "!=", False) & Domain("employee_id", "in", self.filtered("user_id").ids)).write(
            {"read_on": False, "read_how": False, "read_as": False})

    def action_notice_texts(self):
        """For people without a login: a manager asks them, and writes it down."""
        return self.env["staff.notice.texts"]._page(self)


class Resource(models.Model):
    """This is where Odoo keeps the login of an employee. Whatever changes it, comes through here, and not always through the employee."""
    _inherit = "resource.resource"

    def write(self, vals):
        moved = self.filtered(lambda one: one.user_id.id != (vals["user_id"] or False)) if "user_id" in vals else self.browse()
        done = super().write(vals)
        if moved:
            self.env["hr.employee"].sudo().with_context(active_test=False).search([("resource_id", "in", moved.ids)])._other_login()
        return done
