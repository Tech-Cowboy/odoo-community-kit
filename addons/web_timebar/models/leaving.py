"""What has to happen when a timeline goes, so that nobody meets an empty page.

A package puts its timeline next to the other views by writing `timebar` into one of Odoo's actions. Odoo deletes the view together with the
package, but leaves the word in its action, and then the page doesn't open any more. So the word goes with the view. The packages themselves
have nothing to do for this, also those that other people write."""
from odoo import api, models


class IrUiView(models.Model):
    _inherit = "ir.ui.view"

    def unlink(self):
        without = set(self.filtered(lambda view: view.type == "timebar").mapped("model"))
        result = super().unlink()
        if without:
            without -= set(self.search([("type", "=", "timebar"), ("model", "in", list(without))]).mapped("model"))
            self.env["ir.actions.act_window"]._timebar_leave(without)
        return result


class IrActionsActWindow(models.Model):
    _inherit = "ir.actions.act_window"

    @api.model
    def _timebar_leave(self, names=None):
        """Take the timeline out of the actions for these models, or out of all."""
        domain = [("view_mode", "like", "timebar")] + ([] if names is None else [("res_model", "in", list(names))])
        for action in self.sudo().search(domain):
            action.view_ids.filtered(lambda line: line.view_mode == "timebar").unlink()
            action.view_mode = ",".join(mode for mode in action.view_mode.split(",") if mode != "timebar") or "list,form"
