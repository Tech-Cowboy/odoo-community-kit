from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

from odoo.addons.staff_bridge.models.enterprise import EnterpriseError

from .words import number, pretty


class StaffTextMine(models.TransientModel):
    """The page where everybody decides for themselves."""
    _name = "staff.text.mine"
    _description = "My Texts"

    number = fields.Char("Your cell phone")
    on = fields.Boolean(readonly=True)
    company = fields.Char(readonly=True)

    def _compute_display_name(self):
        self.display_name = "My texts"

    def _me(self):
        me = self.env.user.sudo().employee_id
        if not me:
            raise UserError("Your login doesn't belong to an employee yet. Ask your manager.")
        return me

    @api.model
    def action_mine(self):
        me = self._me()
        mine = self.create({"number": pretty(me.text_number) or me.work_phone, "on": bool(me.text_number), "company": self.env.company.name})
        return {"type": "ir.actions.act_window", "name": "My texts", "res_model": self._name, "res_id": mine.id, "views": [(False, "form")], "target": "main"}

    def action_yes(self):
        me, found = self._me(), number(self.number)
        if not found:
            raise UserError("That is not a complete phone number. In the US it has ten digits, with the area code.")
        try:
            stopped = self.env["staff.bridge.enterprise"]._ask("phone.blacklist", "search", domain=[("number", "=", found)], limit=1)
        except EnterpriseError:
            stopped = False  # it is asked again before anything goes out
        if stopped:
            raise UserError("This number is on the STOP list. Ask your manager to take it off in Enterprise first.")
        if me.text_number != found:
            texts = self.env["staff.text"].sudo()
            # Every new number gets a text, and somebody pays for it
            if texts.search_count([("employee_id", "=", me.id), ("create_uid", "=", self.env.uid), ("create_date", ">", fields.Datetime.now() - timedelta(days=1))]) >= 3:
                raise UserError("That is a lot of changes for one day. Try again tomorrow, or ask your manager.")
            me._texts_off("They changed their number.")
            me.write({"text_number": found, "text_since": fields.Datetime.now()})
            texts._tell(me, "You said yes to texts from work. Message and data rates may apply. To stop them, open Texts, My texts.", urgent=True)
        return self.action_mine()

    def action_no(self):
        self._me()._texts_off("They turned texts off.")
        return self.action_mine()
