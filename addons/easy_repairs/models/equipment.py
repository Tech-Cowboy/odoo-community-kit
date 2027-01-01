"""Equipment gets a picture, a place, what is broken right now, and a label with a code for the phone."""
import io

import qrcode

from odoo import api, fields, models
from odoo.tools.image import image_data_uri

from .request import OPEN


class MaintenanceEquipment(models.Model):
    _inherit = "maintenance.equipment"

    photo = fields.Image("Photo", max_width=1600, max_height=1600)
    photo_small = fields.Image("Small Photo", related="photo", max_width=480, max_height=480, store=True)
    place = fields.Char("Where It Is", tracking=True)
    used_by = fields.Char("Used By (Name)", compute="_compute_used_by", compute_sudo=True)
    is_broken = fields.Boolean("Broken Right Now", compute="_compute_broken", search="_search_is_broken", compute_sudo=True)
    broken = fields.Char("What Is Broken", compute="_compute_broken", compute_sudo=True)

    @api.depends("owner_user_id")
    def _compute_used_by(self):
        # With the Employees app, Odoo fills in whoever typed the machine as its owner and hides that. Then only a person or department counts.
        has_employees = "employee_id" in self._fields
        for thing in self:
            thing.used_by = (thing.employee_id.name or thing.department_id.name) if has_employees else thing.owner_user_id.name

    @api.depends("maintenance_ids.state", "maintenance_ids.name", "maintenance_ids.maintenance_type")
    def _compute_broken(self):
        # Everybody may know that a machine is broken, also those who can't open the repair. Regular care doesn't count.
        for thing in self:
            repairs = thing.maintenance_ids.filtered(lambda request: request.state in OPEN and request.maintenance_type != "preventive")
            thing.is_broken = bool(repairs)
            thing.broken = " · ".join(repairs.mapped("name"))

    def _search_is_broken(self, operator, value):
        if operator != "in":
            return NotImplemented
        repairs = self.env["maintenance.request"].sudo().search_fetch([
            ("equipment_id", "!=", False), ("state", "in", OPEN), ("maintenance_type", "!=", "preventive"),
        ], ["equipment_id"])
        return [("id", "in" if True in value else "not in", repairs.equipment_id.ids)]

    def _for_page(self, reported=False):
        """What the page for the phone shows about a machine. "reported" adds what is open: what it is, since when, and who has it."""
        self.ensure_one()
        values = {
            "id": self.id, "name": self.name, "place": self.place or "", "used_by": self.used_by or "", "broken": self.is_broken,
            "photo": bool(self.photo_small), "version": self.write_date.timestamp(),
        }
        if reported:
            repairs = self.sudo().maintenance_ids.filtered(lambda request: request.state in OPEN and request.maintenance_type != "preventive")
            values["reported"] = [{
                "id": repair.id, "name": repair.name, "since": fields.Datetime.to_string(repair.create_date), "who": repair.user_ids.mapped("name"),
                "urgent": repair.priority == "3",
            } for repair in repairs.sorted("create_date", reverse=True)[:3]]
        return values

    # ---- buttons -----------------------------------------------------------------------------------------------------------------------

    def easy_report_this(self):
        self.ensure_one()
        return {**self.env["ir.actions.actions"]._for_xml_id("easy_repairs.page"), "params": {"thing": self.id}}

    # ---- labels ------------------------------------------------------------------------------------------------------------------------

    def _label_address(self):
        """The address in the code: the one people reach this system at, from the settings."""
        self.ensure_one()
        key = self._guests_may() and self.sudo().label_key
        return f"{self.get_base_url()}/fix/{self.id}" + (f"/{key}" if key else "")

    def _label_code(self):
        """The code as a picture inside the page, so that printing doesn't have to fetch anything.

        It has sharp edges. The picture Odoo makes for barcodes on reports has soft grey lines between the squares, and the reader we
        tested with couldn't read large, clear pictures of it."""
        code = qrcode.QRCode(error_correction=qrcode.ERROR_CORRECT_M, box_size=12, border=0)
        code.add_data(self._label_address())
        picture = io.BytesIO()
        code.make_image().save(picture)
        return image_data_uri(picture.getvalue())

    @api.model
    def _label_sheets(self, things):
        """Ten labels to a sheet, two next to each other.

        Odoo only checks the first of the machines in the address of a report. If that is one of ours, it prints the others, whoever they belong to."""
        things.check_access("read")
        things = list(things)
        rows = [things[at:at + 2] for at in range(0, len(things), 2)]
        return [rows[at:at + 5] for at in range(0, len(rows), 5)]
