from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class StaffReviewGoal(models.Model):
    _name = "staff.review.goal"
    _description = "Goal"
    _order = "reached, due, id"

    review_id = fields.Many2one("staff.review", required=True, ondelete="cascade", index=True)
    employee_id = fields.Many2one(related="review_id.employee_id", related_sudo=False, string="Name")
    name = fields.Char("Goal", required=True)
    due = fields.Date("By")
    reached = fields.Boolean()

    # What somebody was told is done stays as they read it. Only whether they reached a goal is still written down afterwards.
    @api.model_create_multi
    def create(self, vals_list):
        goals = super().create(vals_list)
        goals._keep_done()
        return goals

    def write(self, vals):
        if "review_id" in vals and not self.env.su:
            raise AccessError(_("A goal stays in the review it was written for."))
        if set(vals) - {"reached"}:
            self._keep_done()
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _keep_done(self):
        if not self.env.su and any(goal.review_id.state == "done" for goal in self):
            raise UserError(_("This review is done. Open it again to change its goals."))
