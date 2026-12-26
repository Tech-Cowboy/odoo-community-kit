"""Points that live in Enterprise, and the workshops that staff can book with them.

Nothing is decided here. One server action over there says what everybody has and what is open, and makes the booking: it checks the
points and the free places in the same step in which it takes them. What is stored here is a copy to look at, so that the page opens
fast, and also while Enterprise is away. The bridge user has no other right on points or events than to run that one action."""
import logging
from datetime import datetime

from odoo import api, fields, models
from odoo.exceptions import UserError

from odoo.addons.staff_bridge.models.enterprise import EnterpriseError

_logger = logging.getLogger(__name__)
NO = {
    "full": "Somebody else took the last place. No points were used.",
    "points": "You don't have enough points for this one. No points were used.",
    "closed": "This workshop can't be booked any more. No points were used.",
    "unknown": "You have no points yet. Ask your manager.",
}


def plain(record, name):
    """A value the way it arrives over the bridge."""
    value = record[name]
    if isinstance(value, models.BaseModel):
        return value.id if record._fields[name].type == "many2one" else sorted(value.ids)
    return str(value) if isinstance(value, datetime) else value


class StaffPoints(models.Model):
    _name = "staff.points"
    _description = "Staff Points"
    _order = "points desc, id"

    # Without the bypass, staff could not open their own page: only HR may read employee records.
    employee_id = fields.Many2one("hr.employee", required=True, index=True, ondelete="cascade", bypass_search_access=True)
    points = fields.Integer()
    mine = fields.Boolean(compute="_compute_pages")
    open_ids = fields.Many2many("staff.workshop", string="Use them for", compute="_compute_pages")
    going_ids = fields.Many2many("staff.workshop", string="You are going to", compute="_compute_pages")

    _once = models.Constraint("UNIQUE (employee_id)", "One line for each person.")

    @api.depends("employee_id")
    @api.depends_context("uid")
    def _compute_display_name(self):
        for one in self:
            one.display_name = "My points" if one.sudo().employee_id.user_id == self.env.user else one.sudo().employee_id.name

    @api.depends_context("uid")
    def _compute_pages(self):
        coming = self.env["staff.workshop"].search([("start", ">", fields.Datetime.now())])
        for one in self:
            person = one.sudo().employee_id
            one.mine = person.user_id == self.env.user
            one.going_ids = coming.filtered(lambda workshop: person in workshop.sudo().employee_ids)
            one.open_ids = coming - one.going_ids

    @api.model
    def action_mine(self):
        mine = self.search([("employee_id.user_id", "=", self.env.uid)], limit=1)
        if not mine:
            raise UserError(NO["unknown"])
        return {"type": "ir.actions.act_window", "name": "My points", "res_model": self._name, "res_id": mine.id, "views": [(False, "form")]}

    # ------------------------------------------------------------ the one question
    @api.model
    def _bridge_ask(self, do, **values):
        number = self.env["ir.config_parameter"].sudo().get_int("bridge_points.action")
        if not number:
            raise EnterpriseError("The number of the server action is missing, under Settings > Staff Bridge.")
        answer = self.env["staff.bridge.enterprise"]._ask("ir.actions.server", "run", ids=[number], context={"staff_points": {"do": do, **values}})
        if not isinstance(answer, dict) or "people" not in answer or "workshops" not in answer:
            raise EnterpriseError(f"Server action {number} says nothing about points. Is it the right number?")
        return answer

    @api.model
    def _bridge_book(self, employee, workshop):
        """Who it is comes from the login here. The price and the balance are not sent, because nobody there would believe them."""
        answer = self._bridge_ask("book", contact=employee.bridge_contact, workshop=workshop.number)
        self._bridge_take_over(answer)
        return answer

    @api.model
    def _bridge_look(self):
        return ", ".join(self._bridge_take_over(self._bridge_ask("look"))) or "No change"

    # ------------------------------------------------------------ keeping the copy
    @api.model
    def _bridge_news(self, answer):
        """[(record here or none yet, what is different)], with None for what is gone."""
        people = {person.bridge_contact: person.id for person in self.env["hr.employee"].sudo().search([("bridge_contact", ">", 0)])}
        rows = {
            ("staff.points", "employee_id"): [{"employee_id": people[row["contact"]], "points": row["points"]} for row in answer["people"] if row["contact"] in people],
            ("staff.workshop", "number"): [{
                **{name: row[name] for name in ("number", "name", "start", "stop", "place", "price")},
                "limited": row["left"] is not None, "left": row["left"] or 0,
                "employee_ids": sorted(people[contact] for contact in row["booked"] if contact in people),
            } for row in answer["workshops"]],
        }
        news = []
        for (model, key), wanted in rows.items():
            here = {plain(one, key): one for one in self.env[model].sudo().search([])}
            for row in wanted:
                one = here.pop(row[key], self.env[model].sudo())
                different = {name: value for name, value in row.items() if not one or plain(one, name) != value}
                if different:
                    news.append((one, different))
            news += [(one, None) for one in here.values()]
        return news

    @api.model
    def _bridge_take_over(self, answer):
        """Copy it, and say in a few words what was new."""
        said = []
        for one, different in self._bridge_news(answer):
            if different is None:
                said.append(f"{one.sudo().display_name}: removed")
                one.unlink()
                continue
            values = {name: [(6, 0, value)] if name == "employee_ids" else value for name, value in different.items()}
            if one:
                one.write(values)
            else:
                one = one.create(values)
            name = one.employee_id.name if one._name == self._name else one.name
            said.append(f"{name}: " + (f"{one.points} points" if one._name == self._name else ", ".join(different)))
        return said

    @api.model
    def _bridge_compare(self):
        if not self.env["ir.config_parameter"].sudo().get_int("bridge_points.action"):
            return 0  # not set up yet, and the rest of the bridge should not suffer from it
        news = self._bridge_news(self._bridge_ask("look"))
        if news:
            self.env["staff.bridge.job"]._add_work("in", "points", 0, once=True)
        return len(news)


class StaffWorkshop(models.Model):
    _name = "staff.workshop"
    _description = "Workshop"
    _order = "start, id"

    number = fields.Integer("Number in Enterprise", required=True, index=True)
    name = fields.Char(required=True)
    start = fields.Datetime(required=True)
    stop = fields.Datetime("End")
    place = fields.Char()
    price = fields.Integer("Points")
    limited = fields.Boolean()
    left = fields.Integer("Places left")
    employee_ids = fields.Many2many("hr.employee", string="Going", groups="hr.group_hr_user", bypass_search_access=True)
    can_book = fields.Boolean(compute="_compute_can_book")
    why_not = fields.Char(compute="_compute_can_book")

    _once = models.Constraint("UNIQUE (number)", "One line for each workshop.")

    @api.depends("price", "limited", "left", "start")
    @api.depends_context("uid")
    def _compute_can_book(self):
        """Only for the button. Whether it really works out is decided in Enterprise."""
        mine = self.env["staff.points"].sudo().search([("employee_id.user_id", "=", self.env.uid)], limit=1)
        for one in self:
            short, going = one.price - mine.points if mine else 0, bool(mine) and mine.employee_id in one.sudo().employee_ids
            one.why_not = "You're in" if going else "Full" if one.limited and one.left < 1 else f"{short} points short" if short > 0 else False
            one.can_book = bool(mine and not one.why_not and one.start and one.start > fields.Datetime.now())

    def action_book(self):
        """Pressing it twice, or again after an answer got lost, is safe: Enterprise knows who has a place already."""
        self.ensure_one()
        self.check_access("read")  # a customer in the portal has no business in Enterprise
        me, points = self.env.user.sudo().employee_id, self.env["staff.points"].sudo()
        try:
            answer = points._bridge_book(me, self.sudo())
        except EnterpriseError as error:
            _logger.warning("Booking a workshop: %s", error)
            raise UserError("That didn't work, or the answer got lost. Please press it again in a few minutes. You won't pay twice.") from error
        name = self.name if self.exists() else "This workshop"
        left = points.search([("employee_id", "=", me.id)]).points
        text = f"You have a place in {name}. Points left: {left}." if answer.get("ok") else NO.get(answer.get("code"), "This place could not be booked.")
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {"message": text, "type": "success" if answer.get("ok") else "warning", "next": {"type": "ir.actions.client", "tag": "soft_reload"}},
        }
