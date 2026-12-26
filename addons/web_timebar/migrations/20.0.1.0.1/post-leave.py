from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """With the first version, a package that was taken off left its timeline in Odoo's actions. Those pages open again."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    known = set(env["ir.ui.view"].search([("type", "=", "timebar")]).mapped("model"))
    asked = set(env["ir.actions.act_window"].search([("view_mode", "like", "timebar")]).mapped("res_model"))
    env["ir.actions.act_window"]._timebar_leave(asked - known)
