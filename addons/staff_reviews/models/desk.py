from datetime import timedelta

from odoo import _, api, fields, models
from odoo.tools import format_date

from odoo.addons.staff_own.models.own import MANAGERS

from .review import AHEAD


class StaffDesk(models.AbstractModel):
    _inherit = "staff.desk"

    @api.model
    def _parts(self):
        reviews, goals, action = self.env["staff.review"], self.env["staff.review.goal"], "staff_reviews.action_reviews"
        today, me = fields.Date.context_today(self), self.env.uid

        def day(value):
            return format_date(self.env, value, date_format="EEE, MMM d")

        parts = super()._parts() + [
            {"order": 20, "name": _("Questions before a talk"), "icon": "forum", "lines": [{
                "name": _("Talk with %s", review.reviewer_id.name), "text": _("A few questions to think about first"), "side": day(review.date),
                "action": action, "id": review.id,
            } for review in reviews.search([("employee_id.user_id", "=", me), ("state", "=", "asked")])]},
            {"order": 80, "name": _("Your goals"), "icon": "flag", "lines": [{
                "name": goal.name, "text": _("The day for this has passed") if goal.due and goal.due < today else "", "side": day(goal.due),
                "late": bool(goal.due and goal.due < today), "action": action, "id": goal.review_id.id,
            } for goal in goals.search([("review_id.employee_id.user_id", "=", me), ("reached", "=", False)])]},
        ]
        if not self.env["staff.own"]._is_manager():
            return parts

        not_asked, remind = _("Not asked to prepare yet"), _("Remind")

        def talk(review):
            line = {"name": review.employee_id.name, "text": not_asked if review.state == "planned" else review.status,
                    "side": day(review.date), "late": review.date < today, "action": action, "id": review.id}
            button = {"button": remind, "model": "staff.review", "method": "action_remind", "ids": review.ids}
            return {**line, **(button if review.state == "asked" and review.has_login else {})}

        others = [user for user in self.env.ref(MANAGERS).sudo().all_user_ids.filtered("active").ids if user != me]
        mine = [("reviewer_id", "not in", others), ("employee_id.user_id", "!=", me)]  # also those of a manager who left: somebody has to take over
        near = ["|", "|", ("state", "!=", "planned"), ("by_itself", "=", False), ("date", "<=", today + timedelta(days=AHEAD))]  # next year's talk isn't for today
        soon = goals.search([("review_id.reviewer_id", "not in", others), ("review_id.state", "=", "done"), ("reached", "=", False), ("due", "<=", today + timedelta(days=7))])
        return parts + [
            {"order": 110, "name": _("Talks with your team"), "icon": "forum", "lines": [talk(review) for review in reviews.search([*mine, ("state", "!=", "done"), *near], order="date, id")]},
            {"order": 115, "name": _("Goals to look at"), "icon": "flag", "lines": [{
                "name": goal.employee_id.name, "text": goal.name, "side": day(goal.due), "late": goal.due < today, "action": action, "id": goal.review_id.id,
            } for goal in soon if not goal.review_id.mine]},
        ]

    @api.model
    def _buttons(self):
        plan = [{"name": _("Plan a talk"), "icon": "forum", "action": "staff_reviews.action_reviews"}]
        return super()._buttons() + (plan if self.env["staff.own"]._is_manager() else [])
