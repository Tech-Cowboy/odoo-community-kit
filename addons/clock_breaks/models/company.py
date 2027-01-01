"""Which breaks there are, and how long they are. Set for each company in Attendances, Configuration, Settings."""
from datetime import timedelta
from zoneinfo import ZoneInfo

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

NUMBERS = {"break_meal_minutes": (1, 240), "break_rest_minutes": (1, 120), "break_due": (0.5, 24), "break_ahead": (0, 240), "break_gone": (1, 12)}


class ResCompany(models.Model):
    _inherit = "res.company"

    break_meal = fields.Boolean("Meal break", default=True, help="Off the clock: the time doesn't count as work.")
    break_meal_minutes = fields.Integer("Minutes of a meal break", default=30)
    break_rest = fields.Boolean("Short break", default=True, help="Paid: it is written down, and the hours stay as they are.")
    break_rest_minutes = fields.Integer("Minutes of a short break", default=10)
    break_due = fields.Float("Hours without a meal break", default=5)
    break_remind = fields.Boolean("Remind people of their meal break", default=True)
    break_ahead = fields.Integer("Minutes before", default=30)
    break_gone = fields.Integer("Hours until gone home", default=4)

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._break_only_odoos(vals) for vals in vals_list])

    def write(self, vals):
        return super().write(self._break_only_odoos(vals))

    @api.model
    def _break_only_odoos(self, vals):
        """Whoever switches on Odoo's own breaks, from anywhere, switches off our meal break, as on the page of the settings. A program that only
        knows Odoo can't say so itself, and would fail."""
        return {"break_meal": False, **vals} if vals.get("attendance_break_management") else vals

    @api.constrains("break_meal", "attendance_break_management")
    def _check_break_once(self):
        if any(company.break_meal and company.attendance_break_management for company in self):
            raise ValidationError(_("With Odoo's “Break Management on Checkout”, people write down their break when they leave. Together with the "
                                    "button for the meal break, it would count twice. Please choose one of the two."))

    @api.constrains(*NUMBERS)
    def _check_break_numbers(self):
        for company in self:
            for name, (least, most) in NUMBERS.items():
                if not least <= company[name] <= most:
                    raise ValidationError(_("%(what)s: please choose a number from %(least)s to %(most)s.", what=self._fields[name]._description_string(self.env), least=least, most=most))

    def _break_rules(self):
        """(hours of work without a meal break, how long that has to be, how long until somebody has gone home)"""
        return timedelta(hours=self.break_due), timedelta(minutes=self.break_meal_minutes), timedelta(hours=self.break_gone)

    def _break_zone(self):
        """A new Odoo is on UTC, wherever it is, and most people never change that. Then the clock of whoever is looking counts."""
        names = (self.tz, self.env.context.get("tz"), self.env.user.tz)
        return ZoneInfo(next((name for name in names if name and name != "UTC"), "UTC"))


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    break_meal = fields.Boolean(related="company_id.break_meal", readonly=False)
    break_meal_minutes = fields.Integer(related="company_id.break_meal_minutes", readonly=False)
    break_rest = fields.Boolean(related="company_id.break_rest", readonly=False)
    break_rest_minutes = fields.Integer(related="company_id.break_rest_minutes", readonly=False)
    break_due = fields.Float(related="company_id.break_due", readonly=False)
    break_remind = fields.Boolean(related="company_id.break_remind", readonly=False)
    break_ahead = fields.Integer(related="company_id.break_ahead", readonly=False)
    break_gone = fields.Integer(related="company_id.break_gone", readonly=False)

    @api.model_create_multi
    def create(self, vals_list):
        """Odoo saves one setting after the other. If both of these change, they have to change at once, or they contradict each other for a moment."""
        for vals in vals_list:
            company = self.env["res.company"].browse(vals.get("company_id")) or self.env.company
            both = {name: vals[name] for name in ("break_meal", "attendance_break_management") if name in vals and vals[name] != company[name]}
            if len(both) == 2:
                company.write(both)
        return super().create(vals_list)

    @api.onchange("break_meal")
    def _onchange_break_meal(self):
        if self.break_meal:
            self.attendance_break_management = False

    @api.onchange("attendance_break_management")
    def _onchange_attendance_break_management(self):
        if self.attendance_break_management:
            self.break_meal = False
