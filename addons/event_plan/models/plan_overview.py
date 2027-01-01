"""All events on one page: what is due in the next two weeks, and how each event stands."""

from datetime import timedelta

from odoo import api, fields, models
from odoo.tools import format_date

from ..clock import local, now, zone_of

AHEAD = 14
MOST_EVENTS = 80


class EventPlan(models.AbstractModel):
    _inherit = "event.plan"

    @api.model
    def overview(self):
        """Today is the day of whoever looks. The date of a task is the one at its event."""
        self._check_planner()
        today = fields.Date.context_today(self)
        events = self.env["event.event"].search([("date_end", ">=", now() - timedelta(days=AHEAD))], order="date_begin, id")
        tasks = self.env["project.task"].search_fetch(
            [("project_id.event_id", "in", events.ids), ("project_id.active", "=", True), ("parent_id", "=", False)],
            ["name", "state", "date_deadline", "user_ids", "project_id"], order="date_deadline, sequence, id")
        of_event = tasks.grouped(lambda task: task.project_id.event_id)
        cards, due = [], []
        for place, event in enumerate(events):
            its_tasks = of_event.get(event, tasks.browse())
            cards.append(self._card(event, its_tasks, today, place % 8 + 1))
            if event.kanban_state != "cancel":
                due += self._due(event, its_tasks, today, place % 8 + 1)
        due.sort(key=lambda line: (line["day"], line["event"], line["id"]))
        # An event that is over stays on the page only as long as something is left to do.
        cards = [card for card in cards if not card["over"] or card["open"]]
        return {
            "due": due, "late": sum(line["late"] for line in due), "events": cards[:MOST_EVENTS], "more": max(0, len(cards) - MOST_EVENTS),
            "headings": self._headings(due, today), "people": sorted({person for line in due for person in line["people"]}),
        }

    @api.model
    def _due(self, event, tasks, today, color):
        """Open tasks up to two weeks from now, everything that is late, and the partners to get back to."""
        zone, lines = zone_of(event), []
        last, common = today + timedelta(days=AHEAD), {"event": event.name, "event_id": event.id, "color": color}
        for task in tasks:
            day = local(task.date_deadline, zone).date() if task.date_deadline and not task.is_closed else None
            if day and day <= last:
                lines.append(dict(common, kind="task", id=task.id, name=task.name, day=day.isoformat(), late=day < today, date=self._day(day),
                                  when=self.env["project.task"]._distance_in_words(task._days_from_event()), people=task.user_ids.mapped("name")))
        for partner in event.plan_partner_ids:
            if partner.follow_up and partner.follow_up <= last and partner.state in ("ask", "asked"):
                whom = " · ".join(part for part in (partner.person, partner.phone) if part)
                lines.append(dict(common, kind="partner", id=partner.id, name=self.env._("Get back to %s", partner.name), day=partner.follow_up.isoformat(),
                                  late=partner.follow_up < today, date=self._day(partner.follow_up), when=whom, people=[]))
        return lines

    @api.model
    def _headings(self, due, today):
        """The days on which something is due, in words. Everything that is late stands together at the top."""
        near, names = {today: self.env._("Today"), today + timedelta(days=1): self.env._("Tomorrow")}, {}
        for line in due:
            day = fields.Date.to_date(line["day"])
            line["group"] = "late" if line["late"] else line["day"]
            names[line["group"]] = self.env._("Late") if line["late"] else near.get(day) or format_date(self.env, day, date_format="EEEE, MMMM d")
        return [{"group": group, "name": name} for group, name in names.items()]

    @api.model
    def _card(self, event, tasks, today, color):
        zone, text = zone_of(event), self.env._
        begin, end = local(event.date_begin, zone).date(), local(event.date_end, zone).date()
        still = tasks.filtered(lambda task: not task.is_closed)
        dated = still.filtered("date_deadline")
        late = sum(local(task.date_deadline, zone).date() < today for task in dated)
        asked = event.plan_partner_ids.filtered(lambda partner: partner.state != "no")
        agreed = asked.filtered(lambda partner: partner.state == "agreed")
        budget = self._show_budget(event) if event.plan_cost_ids else False
        return {
            "id": event.id, "name": event.name, "color": color, "date": self._day(begin) if begin == end else "%s – %s" % (self._day(begin), self._day(end)),
            "days": (begin - today).days, "over": end < today, "on": begin <= today <= end, "cancelled": event.kanban_state == "cancel",
            "plan": bool(event._plan()), "all": len(tasks), "done": len(tasks) - len(still), "open": len(still), "late": late,
            "next": {"name": dated[0].name, "date": self._day(local(dated[0].date_deadline, zone).date())} if dated else False,
            "partners": text("%(agreed)s of %(all)s partners agreed", agreed=len(agreed), all=len(asked)) if asked else "",
            "budget": budget and (text("Leaves %s", budget["net"]) if budget["leaves"] else text("Costs %s", budget["net"])),
            "lines": len(event.plan_moment_ids),
        }
