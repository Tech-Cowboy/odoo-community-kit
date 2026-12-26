from odoo import fields, models


class StaffReviewGoal(models.Model):
    _name = "staff.review.goal"
    _description = "Goal"
    _order = "reached, due, id"

    review_id = fields.Many2one("staff.review", required=True, ondelete="cascade", index=True)
    employee_id = fields.Many2one(related="review_id.employee_id", string="Name")
    name = fields.Char("Goal", required=True)
    due = fields.Date("By")
    reached = fields.Boolean()
