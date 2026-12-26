from odoo import api, models
from odoo.fields import Domain


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    def _phone_bar_menus(self):
        """The menu of the person who asks. Never as superuser: then it would be everything, and Odoo remembers it for all with the same
        rights."""
        return self.sudo(False).load_menus(False)

    @api.model
    def name_search(self, name="", domain=None, operator="ilike", limit=100):
        """Where somebody chooses a place for the bar, the apps come before their pages. Odoo has them all in one row, by their order number,
        and starts with "Settings/Users & Companies/Users"."""
        if not self.env.context.get("apps_first"):
            return super().name_search(name, domain, operator, limit)
        apps, domain = Domain("parent_id", "=", False), Domain(domain or Domain.TRUE)
        found = super().name_search(name, domain & apps, operator, limit)
        return (found + super().name_search(name, domain & ~apps, operator, limit))[:limit]
