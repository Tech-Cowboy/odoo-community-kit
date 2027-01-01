"""Reports from people without a login. Everything that comes from outside ends up here, and nothing else is open to them."""
import secrets
from datetime import timedelta

from odoo import api, fields, models
from odoo.orm.models import NO_ACCESS

IN_AN_HOUR = 6  # reports about one machine from people without a login
IN_A_DAY = 60  # the same for the whole company. Whoever wants to make trouble with a label gets no further than this
WORDS, TITLE, NAME = 2000, 90, 60  # letters


class MaintenanceEquipment(models.Model):
    _inherit = "maintenance.equipment"

    # Whoever has this key can report something about this machine. It is on its label, so it is no secret, but nobody can guess the others.
    label_key = fields.Char(copy=False, groups=NO_ACCESS)
    guests_may = fields.Boolean("Report Without a Login", compute="_compute_guests_may")

    @api.model
    def _guests_may(self):
        return self.env["ir.config_parameter"].sudo().get_bool("easy_repairs.guests", False)

    def _compute_guests_may(self):
        self.guests_may = self._guests_may()

    @api.model_create_multi
    def create(self, vals_list):
        things = super().create(vals_list)
        if self._guests_may():
            things._new_keys()
        return things

    def _new_keys(self):
        for thing in self.sudo():
            thing.label_key = secrets.token_urlsafe(9)

    def easy_new_label(self):
        """The label got into the wrong hands: from now on the code that is out there asks for a login."""
        self.ensure_one()
        self.check_access("write")
        self._new_keys()
        return self.env.ref("easy_repairs.labels").report_action(self)

    def _guest_report(self, text, who, urgent, photo, had_photo):
        """What became of it: "thanks", "nophoto" if the picture couldn't be read, or "many"."""
        self.ensure_one()
        reports, now = self.env["maintenance.request"], fields.Datetime.now()
        lately = [("guest", "!=", False), ("company_id", "=", (self.company_id or self.env.company).id)]
        if (reports.search_count([*lately, ("equipment_id", "=", self.id), ("create_date", ">", now - timedelta(hours=1))]) >= IN_AN_HOUR
                or reports.search_count([*lately, ("create_date", ">", now - timedelta(days=1))]) >= IN_A_DAY):
            return "many"
        # A text field on the web ends its lines with two signs. A long first line is no title, so the list shows the beginning of it
        text = text.replace("\r\n", "\n").strip()[:WORDS]
        if len(first := text.partition("\n")[0]) > TITLE:
            text = f"{first[:TITLE].rsplit(' ', 1)[0]} ...\n{text}"
        picture = reports._photo_or_nothing(photo)
        guest = " ".join(who.split())[:NAME] or self.env._("Somebody")
        reports._report(text, self, self.company_id or self.env.company, "", urgent, picture, {"reporter_id": False, "guest": guest})
        return "nophoto" if had_photo and not picture else "thanks"

    def _guest_since(self):
        """Since when something about it is open, for the page. Not what it is, and not who said so."""
        opened = self.maintenance_ids.filtered(lambda request: request.state in ("normal", "changes_requested", "approved") and request.maintenance_type != "preventive")
        return max(opened.mapped("create_date"), default=False)


class MaintenanceRequest(models.Model):
    _inherit = "maintenance.request"

    guest = fields.Char("Reported By (No Login)", readonly=True, copy=False)
