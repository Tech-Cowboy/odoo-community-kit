from odoo import api, fields, models

MANAGERS = "manager_page.group_manager"


class ManagerArea(models.Model):
    """Who looks after what. It only sorts the page: what somebody may see and do is decided by the rights in each app, and by nothing here."""

    _name = "manager.area"
    _description = "Area on the manager page"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    about = fields.Char("What is in it", translate=True)
    icon = fields.Char(required=True, default="inbox")
    sequence = fields.Integer(default=50)
    user_ids = fields.Many2many("res.users", string="Who looks after it", domain=lambda self: [("all_group_ids", "in", self.env.ref(MANAGERS).ids)])
    in_use = fields.Boolean(compute="_compute_in_use", search="_search_in_use")

    @api.depends_context("uid")
    def _compute_in_use(self):
        """Nobody has to decide who looks after apps that aren't there."""
        used = self._in_use()
        for area in self:
            area.in_use = area in used

    def _search_in_use(self, operator, value):
        return [("id", "in" if operator == "in" else "not in", self._in_use().ids)] if operator in ("in", "not in") else NotImplemented

    def _in_use(self):
        parts = self.env["manager.page"]._parts()
        return self.browse({self._of(part).id for part in parts if part._there()})

    def _of(self, part):
        """Where a part stands. One with a name that isn't there goes to the end instead of breaking the page."""
        return self.env.ref(part._area, raise_if_not_found=False) or self.search([], order="sequence desc, id desc", limit=1)

    def _managers(self):
        """Who was named for it and still is a manager."""
        return self.user_ids.filtered(lambda user: user.has_group(MANAGERS))

    def _mine(self):
        """What was given to me, and what nobody was given. Whoever was given nothing at all looks after everything."""
        given = self.filtered(lambda area: self.env.user in area._managers())
        return given + self.filtered(lambda area: not area._managers()) if given else self
