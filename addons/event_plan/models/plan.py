"""The page of one plan: who may open it, and what it shows.

Every method without an underscore can be called by everybody who is logged in. So each of them starts with `_event` or `_task`, which let nobody
through who doesn't run events; the records themselves are then read and written with that person's own rights.
"""

from zoneinfo import ZoneInfo

from odoo import api, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import format_amount, format_date, format_time
from odoo.tools.misc import get_lang

from ..clock import NIGHT_ENDS, local, now, today_in, zone_of
from .event import PLANNER


class EventPlan(models.AbstractModel):
    _name = "event.plan"
    _description = "Plan of an event"

    # ---- who may ----------------------------------------------------------------------------------------------------------------------

    @api.model
    def _check_planner(self):
        if not self.env.user.has_group(PLANNER):
            raise AccessError(self.env._("Only people who run events can open this page. That is the right \"Events: User\"."))

    @api.model
    def _event(self, event_id):
        self._check_planner()
        event = self.env["event.event"].browse(int(event_id)).exists()
        if not event:
            raise UserError(self.env._("This event isn't there any more."))
        event.check_access("write")
        return event

    @api.model
    def _task(self, task_id):
        self._check_planner()
        task = self.env["project.task"].browse(int(task_id)).exists()
        if not task:
            raise UserError(self.env._("This task isn't there any more. Somebody may have deleted it."))
        task.check_access("write")
        if not task.project_id.event_id:
            raise UserError(self.env._("This task doesn't belong to an event."))
        return task

    # ---- the page ---------------------------------------------------------------------------------------------------------------------

    @api.model
    def load(self, event_id):
        event = self._event(event_id)
        plan = event._plan()
        tasks = self._show_tasks(event)
        return {
            "event": self._show_event(event),
            "plan": plan.id,
            "in_archive": not plan and bool(event.with_context(active_test=False).plan_ids),
            "tasks": tasks,
            "counts": {
                "all": len(tasks), "done": sum(task["done"] for task in tasks), "late": sum(task["group"] == "late" for task in tasks),
                "next": next(({"name": task["name"], "date": task["date"]} for task in tasks if not task["done"]), False),
            },
            "partners": self._show_partners(event),
            "budget": self._show_budget(event),
            "day": self._show_day(event),
            "people": self._people(event),
            "areas": self.env["project.tags"].search_read([], ["name", "color"], order="name"),
        }

    @api.model
    def _show_event(self, event):
        zone = zone_of(event)
        begin, end, today = local(event.date_begin, zone), local(event.date_end, zone), today_in(zone)
        days, year = (begin.date() - today).days, "" if begin.year == today.year else ", y"
        if begin.date() == end.date() or (end - begin).total_seconds() < 86400 and end.time() < NIGHT_ENDS:
            when = "%s, %s – %s" % (format_date(self.env, begin.date(), date_format="EEEE, MMMM d" + year), self._clock(begin), self._clock(end))
        else:
            when = "%s – %s" % (format_date(self.env, begin.date(), date_format="EEE, MMM d"),
                                format_date(self.env, end.date(), date_format="EEE, MMM d" + year))
        return {
            "id": event.id, "name": event.name, "when": when,
            "days": days, "over": end.date() < today, "on": begin.date() <= today <= end.date(), "cancelled": event.kanban_state == "cancel",
            "place": event.address_id.name or "", "responsible": event.user_id.name or "",
            "begin": begin.strftime("%Y-%m-%dT%H:%M"), "end": end.strftime("%Y-%m-%dT%H:%M"),
            "zone": event.date_tz if self._zones_differ(event) else "",
        }

    @api.model
    def _zones_differ(self, event):
        """Two names can mean the same time, for example America/Chicago and US/Central."""
        return local(event.date_begin, zone_of(event)) != local(event.date_begin, ZoneInfo(self.env.user.tz or "UTC"))

    @api.model
    def _clock(self, moment):
        """ "4:00 PM" or "16:00", as this language writes it, and without the zero that Odoo puts in front."""
        twelve_hours = "%p" in get_lang(self.env).time_format
        return format_time(self.env, moment.time(), time_format="h:mm a" if twelve_hours else "HH:mm")

    @api.model
    def _money(self, amount, currency):
        """ "$430" as people write it, cents only where there are some."""
        amount = currency.round(amount)
        said = format_amount(self.env, amount, currency, trailing_zeroes=bool(amount % 1))
        return said.replace("\N{NO-BREAK SPACE}", "", 1) if currency.position == "before" and len(currency.symbol) == 1 else said

    @api.model
    def _day(self, day):
        """ "Sat, Mar 6", with the year only if it is another one."""
        return format_date(self.env, day, date_format="EEE, MMM d" if abs((day - now().date()).days) < 300 else "MMM d, y")

    @api.model
    def _people(self, event):
        company = event.company_id or self.env.company
        users = self.env["res.users"].search([("share", "=", False), ("company_ids", "in", company.ids)], order="name", limit=500)
        return [{"id": user.id, "name": user.name} for user in users]

    # ---- partners and budget ----------------------------------------------------------------------------------------------------------

    @api.model
    def _show_partners(self, event):
        today = today_in(zone_of(event))
        roles = dict(self.env["event.plan.partner"]._fields["role"]._description_selection(self.env))
        return [{
            "id": partner.id, "name": partner.name, "role_name": roles[partner.role], "state": partner.state,
            "person": partner.person or "", "phone": partner.phone or "", "brings": partner.brings or "",
            "follow_up": self._day(partner.follow_up) if partner.follow_up else "",
            "due": bool(partner.follow_up and partner.follow_up <= today and partner.state in ("ask", "asked")),
        } for partner in event.plan_partner_ids]

    @api.model
    def _show_budget(self, event):
        """Everything as text and as number: the page shows the text, the fields for typing need the number."""
        text, lines = self.env._, event.plan_cost_ids
        currency = (event.company_id or self.env.company).currency_id
        costs, income = lines.filtered(lambda line: line.kind == "cost"), lines.filtered(lambda line: line.kind == "income")
        planned = sum(costs.mapped("planned")) - sum(income.mapped("planned"))
        looks = currency.round(sum(line._counts() for line in costs) - sum(line._counts() for line in income))
        to_pay = sum(line._counts() for line in costs if not line.paid)
        to_come = sum(line._counts() for line in income if not line.paid)
        apart = currency.round(looks - planned)
        says = compare = short = ""
        if lines:
            net, difference = self._money(abs(looks), currency), self._money(abs(apart), currency)
            short = "%s %s" % ("+" if looks < 0 else "\N{MINUS SIGN}", net) if looks else net
            says = text("As it looks today, this event costs you %s.", net) if looks >= 0 else text("As it looks today, this event leaves you %s.", net)
            if not apart:
                compare = text("Exactly as planned.")
            elif (apart > 0) == (looks >= 0):  # costs more, or leaves more
                compare = text("%s more than planned.", difference)
            else:
                compare = text("%s less than planned.", difference)
        return {
            "says": says, "short": short, "compare": compare, "over": apart > 0, "currency": currency.symbol,
            "net": self._money(abs(looks), currency), "leaves": looks < 0,
            "to_pay": self._money(to_pay, currency) if to_pay else "", "to_come": self._money(to_come, currency) if to_come else "",
            "sides": [{
                "kind": kind, "planned": self._money(sum(part.mapped("planned")), currency),
                "counts": self._money(sum(line._counts() for line in part), currency),
                "lines": [{
                    "id": line.id, "name": line.name, "planned": line.planned, "planned_says": self._money(line.planned, currency),
                    "real": line.real if line.real_known else False,  # False: nobody typed an amount, which is not the same as 0
                    "real_says": self._money(line.real, currency) if line._has_real() else "", "paid": line.paid, "partner": line.partner_id.name or "",
                    "over": bool(line._has_real() and (line.real > line.planned if kind == "cost" else line.real < line.planned)),
                } for line in part],
            } for kind, part in (("cost", costs), ("income", income))],
        }

    @api.model
    def pay(self, cost_id, paid):
        self._check_planner()
        line = self.env["event.plan.cost"].browse(int(cost_id)).exists()
        if not line:
            raise UserError(self.env._("This line isn't there any more."))
        line.paid = bool(paid)
        return self.load(line.event_id.id)
