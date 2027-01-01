"""Who may order: one tick at a person."""
from odoo import Command, api, fields, models


class ResUsers(models.Model):
    _inherit = "res.users"

    orders_supplies = fields.Boolean(
        "Orders Supplies", compute="_compute_orders_supplies", inverse="_inverse_orders_supplies", groups="base.group_erp_manager",
        help="Hears what runs low, orders it, changes the list, and sees prices.")

    @api.depends("all_group_ids")
    def _compute_orders_supplies(self):
        buyers = self.env.ref("easy_supplies.group_buyer")
        for user in self:
            user.orders_supplies = buyers in user.all_group_ids

    def _inverse_orders_supplies(self):
        buyers = self.env.ref("easy_supplies.group_buyer")
        for user in self:
            user.group_ids = [Command.link(buyers.id) if user.orders_supplies else Command.unlink(buyers.id)]
