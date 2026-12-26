"""A small nursery: Owen repairs, Dana is the manager, Lena and Theo have no rights in Maintenance at all."""
import base64
import io

from PIL import Image

from odoo import Command
from odoo.tests import TransactionCase, new_test_user


class Nursery(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.tz = "America/Chicago"
        if "tz" in cls.env.company._fields:
            cls.env.company.tz = "UTC"  # as it is when nobody ever set it: everything has to work with the people's own zone
        cls.owen, cls.dana, cls.lena, cls.theo = (
            new_test_user(cls.env, f"{name}@juniperlane.example", groups, name=f"{name.title()} Test", email=f"{name}@juniperlane.example", tz="America/Chicago", notification_type="inbox")
            for name, groups in [
                ("owen", "base.group_user"), ("dana", "base.group_user,maintenance.group_equipment_manager"), ("lena", "base.group_user"), ("theo", "base.group_user"),
            ])
        cls.team = cls.env["maintenance.team"].create({"name": "Repairs", "member_ids": [Command.set(cls.owen.ids)]})
        cls.pump = cls.env["maintenance.equipment"].create({
            "name": "Irrigation pump", "place": "Greenhouse 2", "maintenance_team_id": cls.team.id, "category_id": False, "technician_user_id": False,
        })

    def report(self, who=None, text="Water drips", thing=None, **values):
        """Report something on the page, and get the request it made."""
        page = self.env["maintenance.request"].with_user(who or self.lena)
        answer = page.easy_report(text, thing=(self.pump if thing is None else thing).id, **values)
        return self.env["maintenance.request"].browse(answer["id"])

    def heard(self, person, request=None):
        """The subjects of all messages this person got, the oldest first."""
        domain = [("res_partner_id", "=", person.partner_id.id)] + ([("mail_message_id.res_id", "=", request.id), ("mail_message_id.model", "=", request._name)] if request else [])
        return self.env["mail.notification"].sudo().search(domain, order="id").mail_message_id.sorted("id").mapped("subject")

    def photo(self, width=60, height=40, turn=0, kind="JPEG"):
        """A picture as a phone sends it, as text. "turn" is the note inside that says how to hold it: 6 means turned by 90 degrees."""
        picture = Image.new("RGB", (width, height), "teal")
        exif = Image.Exif()
        if turn:
            exif[0x0112] = turn
        out = io.BytesIO()
        picture.save(out, kind, exif=exif)
        return base64.b64encode(out.getvalue()).decode()
