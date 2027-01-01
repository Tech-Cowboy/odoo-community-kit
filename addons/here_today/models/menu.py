from odoo import models


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    def _load_menus_blacklist(self):
        """No tile that only leads to "This is for managers". Odoo keeps the same menus for all companies of a person, so one that shows the page
        to everybody is enough. In the others, the page says who can open it."""
        hidden = super()._load_menus_blacklist()
        if not self.env["here.today"]._may_look(self.env.user.company_ids):
            hidden += [menu.id for name in ("menu_root", "menu_page") if (menu := self.env.ref(f"here_today.{name}", raise_if_not_found=False))]
        return hidden
