from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _inherit = "res.company"

    clock_at_work = fields.Boolean("Clock in only at work", default=True, help="Counts as soon as there is a workplace.")
    clock_out_too = fields.Boolean("Clock out only at work, too", default=True)
    clock_private = fields.Boolean("Never keep where somebody was", default=True)
    clock_place_ids = fields.One2many("clock.place", "company_id", "Workplaces")

    @api.constrains("clock_private", "attendance_device_tracking")
    def _check_clock_private(self):
        if any(company.clock_private and company.attendance_device_tracking for company in self):
            raise ValidationError(_("Odoo's “Device & Location Tracking” keeps where somebody was. Switch off “Never keep where somebody was” first."))


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    clock_at_work = fields.Boolean(related="company_id.clock_at_work", readonly=False)
    clock_out_too = fields.Boolean(related="company_id.clock_out_too", readonly=False)
    clock_private = fields.Boolean(related="company_id.clock_private", readonly=False)

    @api.model_create_multi
    def create(self, vals_list):
        """Odoo saves one setting after the other. If both of these change, they have to change at once, or they contradict each other for a moment."""
        for vals in vals_list:
            company = self.env["res.company"].browse(vals.get("company_id")) or self.env.company
            both = {name: vals[name] for name in ("clock_private", "attendance_device_tracking") if name in vals and vals[name] != company[name]}
            if len(both) == 2:
                company.write(both)
        return super().create(vals_list)

    @api.onchange("clock_private")
    def _onchange_clock_private(self):
        if self.clock_private:
            self.attendance_device_tracking = False
