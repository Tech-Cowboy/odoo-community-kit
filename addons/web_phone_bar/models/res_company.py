from itertools import zip_longest

from odoo import fields, models

PLACES = ["phone_bar_1_id", "phone_bar_2_id", "phone_bar_3_id", "phone_bar_4_id"]

# A place that nobody has chosen gets the next of these that is installed: what people open most when they only have a phone.
USUAL = [
    "mail.menu_root_discuss", "calendar.mail_menu_calendar", "project_todo.menu_todo_todos", "contacts.menu_contacts",
    "project.menu_main_pm", "crm.crm_menu_root", "hr_attendance.menu_hr_attendance_root", "hr_holidays.menu_hr_holidays_root",
    "point_of_sale.menu_point_root", "sale.sale_menu_root", "stock.menu_stock_root",
]
# These two are for whoever looks after Odoo, and not for on the way. They come after all other apps.
RARE = ["base.menu_management", "base.menu_administration"]


class ResCompany(models.Model):
    _inherit = "res.company"

    phone_bar_1_id = fields.Many2one("ir.ui.menu", "First place on the phone")
    phone_bar_2_id = fields.Many2one("ir.ui.menu", "Second place on the phone")
    phone_bar_3_id = fields.Many2one("ir.ui.menu", "Third place on the phone")
    phone_bar_4_id = fields.Many2one("ir.ui.menu", "Fourth place on the phone")

    def _phone_bar_places(self, chosen=None):
        """The menus for the bar, as far as the person who asks may see them: the four places of this company and then a few more, for
        places that open up in somebody's own choice. `chosen` stands for the company's choice while it is still being made."""
        menus = self.env["ir.ui.menu"]._phone_bar_menus()
        ids = {menu["xmlid"]: menu["id"] for menu in menus.values() if menu.get("xmlid")}
        chosen = [self[place].id for place in PLACES] if chosen is None else chosen
        chosen = [menu if menu in menus and menu not in chosen[:place] else None for place, menu in enumerate(chosen)]
        usual, rare = ([ids[name] for name in names if name in ids] for names in (USUAL, RARE))
        others = [menu for menu in menus["root"]["children"] if menu not in rare]
        best = list(dict.fromkeys([*usual, *others, *rare]))  # each one once
        # Whoever chooses one place changes only that one: the others keep what they have without any choice.
        places = [menu or (None if default in chosen else default) for menu, default in zip_longest(chosen, best[:4])]
        rest = [menu for menu in best if menu not in places]
        places = [menu or (rest.pop(0) if rest else None) for menu in places]
        return [menu for menu in [*places, *rest[:4]] if menu]
