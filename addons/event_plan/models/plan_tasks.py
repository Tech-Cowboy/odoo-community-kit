"""The tasks on the page of a plan: which heading they stand under, ticking, adding, changing. And moving the whole event."""

import re
from datetime import datetime, timedelta

from odoo import api, models
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tools import format_date, html2plaintext, plaintext2html
from odoo.tools.date_utils import float_to_time

from ..clock import due, local, on_the_clock, today_in, utc, zone_of

OPEN, DONE, CALLED_OFF = "01_in_progress", "1_done", "1_canceled"
MOST_LETTERS = 300  # of the description of a task, on the page of the plan


class EventPlan(models.AbstractModel):
    _inherit = "event.plan"

    @api.model
    def _show_tasks(self, event):
        """In the order of the days. `group` says under which heading a task stands on the page."""
        zone = zone_of(event)
        today, first = today_in(zone), local(event.date_begin, zone).date()
        shown = []
        for task in event._plan_tasks().sorted(lambda task: (task.date_deadline or event.date_begin, task.sequence, task.id)):
            day = local(task.date_deadline, zone).date() if task.date_deadline else None
            days = (day - first).days if day else None
            done, waits = task.is_closed, (day - today).days if day else None
            heading, label = self._heading(day, days, waits, first)
            full = html2plaintext(task.description or "").strip()
            shown.append({
                "id": task.id, "name": task.name, "hint": full if len(full) <= MOST_LETTERS else full[:MOST_LETTERS] + "…",
                "hint_simple": self._is_plain_and_short(task.description or "", full), "more_tags": task.tag_ids[1:].mapped("name"),
                "done": done, "called_off": task.state == CALLED_OFF,
                "days": days, "when": self.env["project.task"]._distance_in_words(days) if day else self.env._("No date"),
                "date": self._day(day) if day else "", "day": day.isoformat() if day else "", "late": bool(day and not done and waits < 0),
                "group": "done" if done else heading, "label": label,
                "area": {"id": task.tag_ids[0].id, "name": task.tag_ids[0].name, "color": task.tag_ids[0].color} if task.tag_ids else False,
                "people": [{"id": user.id, "name": user.name} for user in task.user_ids],
            })
        return shown

    @api.model
    def _is_plain_and_short(self, description, text):
        """Only then the small window on this page may change it. It knows plain text, so it would throw away letters in bold, links, pictures,
        and everything it doesn't show."""
        return len(text) <= MOST_LETTERS and set(re.findall(r"<([a-z0-9]+)", str(description).lower())) <= {"p", "br", "div"}

    @api.model
    def _heading(self, day, days, waits, first):
        text = self.env._
        if day is None:
            return "none", text("Without a date")
        if waits < 0:
            return "late", text("Late")
        if days > 0:
            return "after", text("After the event")
        if days == 0:
            return "day", text("On the day")
        if waits == 0:
            return "today", text("Today")
        if waits < 7:
            return "week", text("The next seven days")
        if waits < 14:
            return "next", text("Within two weeks")
        month = format_date(self.env, day, date_format="LLLL").capitalize()
        begun = (day.replace(day=1) - (day - timedelta(days=waits))).days < 14  # some of its days already stand further up
        return day.strftime("%Y-%m"), text("Later in %s", month) if begun else month

    @api.model
    def tick(self, task_id, done):
        task = self._task(task_id)
        if task.is_closed != bool(done):
            task.state = DONE if done else OPEN
        return self.load(task.project_id.event_id.id)

    @api.model
    def save_task(self, event_id, task_id, values):
        """A new task, or changes to one. The day comes as "so many days before or after". No day at all is False, and 0 is the day of the event."""
        event = self._event(event_id)
        plan = event._plan()
        if not plan:
            raise UserError(self.env._("This event has no plan yet."))
        name = " ".join((values.get("name") or "").split())
        if not name:
            raise UserError(self.env._("Write down what there is to do."))
        first, days, area = local(event.date_begin, zone_of(event)).date(), self._whole_days(values.get("days")), self._area_for(values)
        kept = {
            "name": name, "date_deadline": due(first + timedelta(days=days), zone_of(event)) if days is not None else False,
            "tag_ids": [Command.link(area.id)] if area else [], "user_ids": [Command.set([int(values["user"])] if values.get("user") else [])],
        }
        if task_id:
            task = self._task(task_id)
            if task not in event._plan_tasks():
                raise UserError(self.env._("This task belongs to another event."))
            now_shown = next(shown for shown in self._show_tasks(event) if shown["id"] == task.id)
            if now_shown["days"] == days:
                del kept["date_deadline"]  # somebody may have set an exact hour in Odoo's own form
            if [person["id"] for person in now_shown["people"]][:1] == ([int(values["user"])] if values.get("user") else []):
                del kept["user_ids"]  # nor should a second person get lost
            if now_shown["area"] and now_shown["area"]["id"] != area.id:
                kept["tag_ids"].insert(0, Command.unlink(now_shown["area"]["id"]))  # only this one: other tags are none of our business
            if now_shown["hint_simple"] and now_shown["hint"] != (values.get("hint") or "").strip():
                kept["description"] = plaintext2html((values.get("hint") or "").strip()) if values.get("hint") else False
            task.write(kept)
        else:
            hint = (values.get("hint") or "").strip()
            self.env["project.task"].create(dict(kept, project_id=plan.id, description=plaintext2html(hint) if hint else False))
        return self.load(event.id)

    @api.model
    def _whole_days(self, days):
        if days is None or days is False:
            return None
        try:
            days = int(days)
        except (TypeError, ValueError):
            raise UserError(self.env._("Give the days before or after the event as a whole number.")) from None
        if abs(days) > 1000:
            raise UserError(self.env._("That is more than a thousand days away from the event."))
        return days

    @api.model
    def _area_for(self, values):
        """An area from the list, or a new one that was typed in."""
        name = " ".join((values.get("new_area") or "").split())
        if name:
            return self.env["event.plan.checklist"]._area(name)
        return self.env["project.tags"].browse(int(values["area"])).exists() if values.get("area") else self.env["project.tags"]

    @api.model
    def remove_task(self, task_id):
        task = self._task(task_id)
        event = task.project_id.event_id
        task.unlink()
        return self.load(event.id)

    @api.model
    def call_off(self, event_id):
        """The event is cancelled: take what is still open off everybody's list. In Odoo these tasks then say "Cancelled"."""
        event = self._event(event_id)
        event._plan().task_ids.filtered(lambda task: not task.is_closed).state = CALLED_OFF
        return self.load(event.id)

    # ---- moving the event -------------------------------------------------------------------------------------------------------------

    @api.model
    def _new_begin(self, event, begin):
        try:
            return utc(datetime.strptime(begin, "%Y-%m-%dT%H:%M"), zone_of(event))
        except (TypeError, ValueError):
            raise UserError(self.env._("Choose a day and a time.")) from None

    @api.model
    def move_says(self, event_id, begin):
        """What would happen, in sentences, before anything does."""
        event = self._event(event_id)
        begin, slots = self._new_begin(event, begin), len(event.event_slot_ids) if event.is_multi_slots else 0
        says = event._what_moves(begin)
        if slots and begin != event.date_begin:
            says.append(self.env._("One slot moves along.") if slots == 1 else self.env._("%s slots move along.", slots))
        return says

    @api.model
    def move(self, event_id, begin):
        """Another day, the same length. The plan follows in `write` of the event, also when somebody moves it on Odoo's own page."""
        event = self._event(event_id)
        begin = self._new_begin(event, begin)
        zone = zone_of(event)
        by = local(begin, zone) - local(event.date_begin, zone)
        end, meant = on_the_clock((event.plan_end_meant or local(event.date_end, zone)) + by, zone)
        event.write({"date_begin": begin, "date_end": end, "plan_end_meant": meant, "event_slot_ids": self._slots_moved(event, by)})
        return self.load(event.id)

    @api.model
    def _slots_moved(self, event, by):
        """An event with "Multiple Slots": Odoo lets none of them lie outside of the event, so they have to move in the same step."""
        commands = []
        for slot in event.event_slot_ids if event.is_multi_slots else []:
            start, end = (datetime.combine(slot.date, float_to_time(hour)) + by for hour in (slot.start_hour, slot.end_hour))
            commands.append(Command.update(slot.id, {
                "date": start.date(), "start_hour": start.hour + start.minute / 60, "end_hour": end.hour + end.minute / 60}))
        return commands
