"""How a plan comes to life: from a checklist, or like last time. And back: a plan that went well becomes a checklist."""

from datetime import timedelta

from odoo import api, models
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tools import format_date, html2plaintext, plaintext2html

from ..clock import due, local, now, today_in, zone_of


class EventPlan(models.AbstractModel):
    _inherit = "event.plan"

    # ---- what there is to choose from -------------------------------------------------------------------------------------------------

    @api.model
    def choices(self, event_id):
        """The checklists, and the events that are over."""
        event = self._event(event_id)
        text = self.env._
        lists = [{
            "source": "checklist", "id": checklist.id, "name": checklist.name, "about": checklist.about or "",
            "says": text("%s tasks", checklist.line_count), "day": checklist.moment_count,
        } for checklist in self.env["event.plan.checklist"].search([]) if checklist.line_ids]
        return {"event": self._show_event(event), "lists": lists, "earlier": [{
            "source": "event", "id": other.id, "name": other.name, "says": text("%s tasks", len(other._plan_tasks())),
            "same": self._bare(other.name) == self._bare(event.name),
            "about": format_date(self.env, local(other.date_begin, zone_of(other)).date(), date_format="MMMM d, y"), "day": len(other.plan_moment_ids),
        } for other in self._earlier(event, "plan_ids")]}

    @api.model
    def _earlier(self, event, what):
        """The latest events that are over and have a plan, or a timeline. The one with the same name comes first: that is the one from last year."""
        over = self.env["event.event"].search(
            [("id", "!=", event.id), (what, "!=", False), ("date_end", "<", now()), ("kanban_state", "!=", "cancel")], order="date_begin desc", limit=60)
        return (over.filtered(lambda other: self._bare(other.name) == self._bare(event.name)) | over)[:3]

    @api.model
    def _bare(self, name):
        """ "Spring open house 2027" and "Spring Open House" are the same event in two years."""
        return "".join(letter for letter in (name or "").lower() if letter.isalpha())

    @api.model
    def _source(self, source, source_id):
        """The checklist or the event to start from, read with the rights of whoever asks."""
        model = {"checklist": "event.plan.checklist", "event": "event.event"}.get(source)
        record = self.env[model].browse(int(source_id)).exists() if model else None
        if not record:
            raise UserError(self.env._("Choose a checklist or an earlier event."))
        record.check_access("read")
        return record

    @api.model
    def _drafts(self, event, source):
        """The tasks as they would be made. The page shows them first, and "Make the plan" takes exactly these."""
        if source._name == "event.event":
            days_and_values = [(task._days_from_event(), {
                "name": task.name, "description": task.description, "tag_ids": task.tag_ids.ids, "sequence": task.sequence,
                "user_ids": task.user_ids.filtered("active").ids,
            }) for task in source._plan_tasks().sorted("id") if task.state != "1_canceled"]
        else:
            days_and_values = [(line.offset, {
                "name": line.name, "description": plaintext2html(line.hint) if line.hint else False, "tag_ids": line.area_id.ids, "sequence": line.sequence,
                "user_ids": (line.user_id.filtered("active") or event.user_id).ids,
            }) for line in source.line_ids]
        zone = zone_of(event)
        first = local(event.date_begin, zone).date()
        ahead, longest = (first - today_in(zone)).days, max((-days for days, _values in days_and_values if days is not None), default=0)
        drafts = []
        for days, values in days_and_values:
            fits = self._squeezed(days, ahead, longest)
            drafts.append(dict(values, days=fits, date_deadline=due(first + timedelta(days=fits), zone) if fits is not None else False))
        return sorted(drafts, key=lambda draft: (draft["days"] is None, draft["days"] or 0, draft["sequence"])), longest > ahead >= 0

    @api.model
    def _squeezed(self, days, ahead, longest):
        """A list that starts eight weeks before, for an event in three weeks: the last days stay as they are, the rest moves closer together."""
        if days is None or days >= -1 or longest <= ahead or ahead < 0:
            return days if days is None or ahead or days >= 0 else 0
        keep = max(1, min(7, ahead // 2))
        if -days <= keep:
            return days
        return -min(ahead, round(keep + (-days - keep) * (ahead - keep) / (longest - keep)))

    @api.model
    def preview(self, event_id, source, source_id):
        event = self._event(event_id)
        record = self._source(source, source_id)
        drafts, squeezed = self._drafts(event, record)
        text, first = self.env._, local(event.date_begin, zone_of(event)).date()
        tags = {tag.id: tag for tag in self.env["project.tags"].browse({tag for draft in drafts for tag in draft["tag_ids"]})}
        partners, costs, lines = (len(record.plan_partner_ids), len(record.plan_cost_ids), len(record.plan_moment_ids)) if source == "event" else (0, 0, 0)
        brings = [
            partners and (text("One partner, back to \"To ask\"") if partners == 1 else text("%s partners, all back to \"To ask\"", partners)),
            costs and (text("One line in the budget, with what it really was") if costs == 1 else
                      text("%s lines in the budget, with what they really were", costs)),
            lines and (text("One line for the day") if lines == 1 else text("%s lines for the day", lines)),
        ]
        return {
            "squeezed": squeezed, "brings": [line for line in brings if line],
            "tasks": [{
                "name": draft["name"], "when": self.env["project.task"]._distance_in_words(draft["days"]) if draft["days"] is not None else "",
                "date": self._day(first + timedelta(days=draft["days"])) if draft["days"] is not None else "",
                "area": [{"name": tags[tag].name, "color": tags[tag].color} for tag in draft["tag_ids"][:1]],
            } for draft in drafts],
        }

    # ---- making it --------------------------------------------------------------------------------------------------------------------

    @api.model
    def make(self, event_id, source=False, source_id=False):
        """A project with the tasks. Without a source it stays empty, for whoever likes to start from nothing."""
        event = self._event(event_id)
        if event._plan():
            raise UserError(self.env._("This event already has a plan. Somebody else may just have made it: load the page again."))
        record = self._source(source, source_id) if source else None
        drafts = self._drafts(event, record)[0] if record else []
        # Whoever runs events may not make projects in Odoo. The plan is the one project they may have, so this one step is done for them.
        plan = self.env["project.project"].sudo().with_context(mail_auto_subscribe_no_notify=True).create({
            "name": event.name, "event_id": event.id, "company_id": event.company_id.id, "privacy_visibility": "followers",
            "user_id": (event.user_id or self.env.user).id, "date_start": min(today_in(zone_of(event)), local(event.date_begin, zone_of(event)).date()),
            "date": local(event.date_end, zone_of(event)).date(),
        })
        stage = plan.type_ids[:1]
        self.env["project.task"].sudo().with_context(mail_auto_subscribe_no_notify=True, mail_create_nolog=True, mail_notrack=True).create([{
            "name": draft["name"], "description": draft["description"],
            "tag_ids": [Command.set(draft["tag_ids"])], "user_ids": [Command.set(draft["user_ids"])],
            "sequence": place, "date_deadline": draft["date_deadline"], "project_id": plan.id, "stage_id": stage.id,
        } for place, draft in enumerate(drafts, start=1)])
        if source == "event":
            self._bring_the_rest(event, record)
        self._tell_helpers(event, plan)
        return self.load(event.id)

    @api.model
    def _bring_the_rest(self, event, earlier):
        """Partners have to be asked again. What something really cost last time is the best guess for this time."""
        partners = {}
        if not event.plan_partner_ids:
            for partner in earlier.plan_partner_ids:
                partners[partner] = partner.copy({"event_id": event.id, "state": "ask", "follow_up": False})
        if not event.plan_cost_ids:
            self.env["event.plan.cost"].create([{
                "event_id": event.id, "name": line.name, "kind": line.kind, "planned": line._counts(),
                "partner_id": partners[line.partner_id].id if line.partner_id in partners else False,
            } for line in earlier.plan_cost_ids])
        if not event.plan_moment_ids:
            self._day_like(event, earlier)

    @api.model
    def _tell_helpers(self, event, plan):
        """One message for each person, not one for each of forty tasks."""
        text, zone = self.env._, zone_of(event)
        for user in plan.sudo().task_ids.user_ids - self.env.user:
            tasks = plan.task_ids.filtered(lambda task: user in task.user_ids).sorted("date_deadline")
            first = next((task for task in tasks if task.date_deadline), None)
            says = text("One task for %s is yours.", event.name) if len(tasks) == 1 else \
                text("%(count)s tasks for %(event)s are yours.", count=len(tasks), event=event.name)
            if first:
                day = format_date(self.env, local(first.date_deadline, zone).date(), date_format="EEEE, MMMM d")
                says += " " + text("The first one: \"%(task)s\", by %(day)s.", task=first.name, day=day)
            # On their own task and not on the project: that one is private, and the button in the message would lead nowhere.
            (first or tasks[0]).message_notify(
                partner_ids=user.partner_id.ids, author_id=self.env.user.partner_id.id, subject=text("Your tasks for %s", event.name), body=says)

    @api.model
    def bring_back(self, event_id):
        """The plan was put into Odoo's archive, by hand or together with the event."""
        event = self._event(event_id)
        plans = event.sudo().with_context(active_test=False).plan_ids
        if not plans.filtered("active"):
            plans.sorted("id")[-1:].action_unarchive()
        return self.load(event.id)

    # ---- and back ---------------------------------------------------------------------------------------------------------------------

    @api.model
    def save_as_checklist(self, event_id, name):
        """This event as a checklist for the next one: the tasks with their distance, the day with its distance to the start."""
        event = self._event(event_id)
        name, tasks = " ".join((name or "").split()), event._plan_tasks().filtered(lambda task: task.state != "1_canceled")
        if not name or not tasks:
            raise UserError(self.env._("Give the checklist a name.") if tasks else self.env._("There are no tasks in this plan yet."))
        lines = [(task._days_from_event() or 0, task) for task in tasks.sorted(lambda task: (task.sequence, task.id))]
        day = self._day(local(event.date_begin, zone_of(event)).date())
        checklist = self.env["event.plan.checklist"].create({
            "name": name, "company_id": event.company_id.id, "about": self.env._("From \"%(event)s\", %(day)s", event=event.name, day=day),
            "line_ids": [Command.create({
                "name": task.name, "days": min(abs(days), 1000), "side": "after" if days > 0 else "before", "area_id": task.tag_ids[:1].id,
                "hint": html2plaintext(task.description or "").strip().replace("\n", " ")[:300] or False,
                "user_id": task.user_ids.id if len(task.user_ids) == 1 and task.user_ids != event.user_id else False,
            }) for days, task in lines],
            "moment_ids": [Command.create(self._distance(event, moment)) for moment in event.plan_moment_ids],
        })
        return {"id": checklist.id, "name": checklist.name}

    @api.model
    def _distance(self, event, moment):
        """Everything counts from the start, only what comes with or after the end counts from there."""
        zone = zone_of(event)
        at, begin, end = moment._on_the_clock(zone), local(event.date_begin, zone), local(event.date_end, zone)
        side, minutes = ("end", at - end) if at >= end else ("start", at - begin)
        minutes = round(minutes.total_seconds() / 60)
        return {"name": moment.name, "minutes": abs(minutes), "side": ("before_" if minutes < 0 else "after_") + side, "lasts": moment.minutes,
                "who": moment.who, "place": moment.place, "note": moment.note, "team_only": moment.team_only}

    @api.model
    def _day_like(self, event, earlier):
        """The timeline of an earlier event, each line with the same distance to the start on the clock."""
        old, new = zone_of(earlier), zone_of(event)
        by = local(event.date_begin, new) - local(earlier.date_begin, old)
        for moment in earlier.plan_moment_ids:
            moment.copy(dict(moment._at(moment._on_the_clock(old) + by, new), event_id=event.id))
