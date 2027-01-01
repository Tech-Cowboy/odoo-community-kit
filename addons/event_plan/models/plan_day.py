"""The day by the minute: what the planner sees and changes, and what crew and partners get on the page without a login."""

from datetime import datetime, timedelta

from odoo import api, models
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tools import format_date

from ..clock import DAYS_AFTER, NIGHT_ENDS, days_of, local, now, zone_of
from ..examples import EVERYBODY

SHIFTS = (-60, -30, -15, -10, -5, 5, 10, 15, 30, 45, 60, 90, 120)


class EventPlan(models.AbstractModel):
    _inherit = "event.plan"

    # ---- the planner's side -----------------------------------------------------------------------------------------------------------

    @api.model
    def _show_day(self, event):
        moments, zone, moment_now = event.plan_moment_ids.sorted(lambda moment: (moment.start, moment.id)), zone_of(event), now()
        days = days_of([(moment.start, moment.minutes) for moment in moments], zone)
        ends = self._ends(moments, days, event)
        on, following = self._on_and_next(moments, ends, moment_now)
        first, last = local(event.date_begin, zone).date(), local(event.date_end, zone).date()
        lines = []
        for place, (moment, day, end) in enumerate(zip(moments, days, ends)):
            start = local(moment.start, zone)
            lines.append({
                "id": moment.id, "name": moment.name, "who": moment._names(moment.who), "place": moment.place or "", "note": moment.note or "",
                "team_only": moment.team_only, "minutes": moment.minutes, "seen": moment.start.isoformat(),
                "time": self._clock(start), "clock": start.strftime("%H:%M"),
                "until": self._clock(local(end, zone)) if moment.minutes else "", "day": start.date().isoformat(), "group": day.isoformat(),
                "state": "on" if place in on else "over" if place < following else "",
            })
        link = event.env["event.plan.link"].search([("event_id", "=", event.id)], limit=1)
        return {
            "lines": lines,
            "groups": [{"day": day.isoformat(), "name": format_date(self.env, day, date_format="EEEE, MMMM d")} for day in dict.fromkeys(days)],
            "days": [{"day": day.isoformat(), "name": format_date(self.env, day, date_format="EEE, MMM d")} for day in self._days_around(first, last)],
            "first": first.isoformat(), "starts": self._clock(local(event.date_begin, zone)), "evening": local(event.date_begin, zone).hour >= 12,
            "public": sum(not moment.team_only for moment in moments), "link": self._show_link(link) if link else False,
            "next": moments[following].id if following < len(moments) else False,
        }

    @api.model
    def _days_around(self, first, last):
        """The days a line can be on: those of the event, one before for setting up, one after for the night and for clearing up."""
        return [first + timedelta(days=days) for days in range(-1, min((last - first).days, 30) + 2)]

    @api.model
    def _ends(self, moments, days, event):
        """When a line is over: after its minutes, or when the next one of that day begins. The last one ends with the event, or after an hour."""
        zone, ends = zone_of(event), []
        finish = local(event.date_end, zone)
        for place, (moment, day) in enumerate(zip(moments, days)):
            after = next((later.start for later, its_day in zip(moments[place + 1:], days[place + 1:]) if later.start > moment.start and its_day == day), None)
            closes = finish.date() == day or finish.date() == day + timedelta(days=1) and finish.time() < NIGHT_ENDS
            if not after and closes and moment.start < event.date_end:
                after = event.date_end
            ends.append(moment.start + timedelta(minutes=moment.minutes) if moment.minutes else after or moment.start + timedelta(hours=1))
        return ends

    @api.model
    def _on_and_next(self, moments, ends, at):
        """The one rule for "now" and "next", for this page and for the phones: the places of all lines that are running, and of the first that hasn't begun.

        Several can run at the same time: the potting table goes on while somebody says hello. What is running is never what comes next.
        """
        on = [place for place, (moment, end) in enumerate(zip(moments, ends)) if moment.start <= at < end]
        return on, sum(moment.start <= at for moment in moments)

    @api.model
    def _steps(self, moments, ends, since):
        """What is on and what comes next, for every time at which that changes, until everything is over.

        So a phone doesn't have to work it out, and still knows it when it has no connection.
        """
        steps = []
        for at in sorted({since} | {time for time in moments.mapped("start") + ends if time > since}):
            on, following = self._on_and_next(moments, ends, at)
            steps.append({"from": self._seconds(at), "on": on, "next": following})
        return steps

    @api.model
    def _moment(self, moment_id):
        self._check_planner()
        moment = self.env["event.plan.moment"].browse(int(moment_id)).exists()
        if not moment:
            raise UserError(self.env._("This line isn't there any more."))
        self._event(moment.event_id.id)
        return moment

    @api.model
    def save_moment(self, event_id, moment_id, values):
        """Day and time come as they were typed, and mean the time at the event."""
        event = self._event(event_id)
        name = " ".join((values.get("name") or "").split())
        if not name:
            raise UserError(self.env._("Write down what happens."))
        try:
            at = self.env["event.plan.moment"]._at(datetime.strptime("%s %s" % (values.get("day"), values.get("clock")), "%Y-%m-%d %H:%M"), zone_of(event))
            minutes = int(values.get("minutes") or 0)
        except (TypeError, ValueError):
            raise UserError(self.env._("Give the time as hours and minutes, and how long it takes in minutes.")) from None
        kept = {
            **at, "name": name, "minutes": minutes, "who": ", ".join(self.env["event.plan.moment"]._names(values.get("who"))) or False,
            "place": (values.get("place") or "").strip() or False, "note": (values.get("note") or "").strip() or False,
            "team_only": bool(values.get("team_only")),
        }
        if moment_id:
            moment = self._moment(moment_id)
            if moment.event_id != event:
                raise UserError(self.env._("This line belongs to another event."))
            if moment.start == at["start"] and not at["meant"]:
                del kept["meant"]  # only the name or something else changed
            moment.write(kept)
        else:
            self.env["event.plan.moment"].create(dict(kept, event_id=event.id))
        return self.load(event.id)

    @api.model
    def remove_moment(self, moment_id):
        moment = self._moment(moment_id)
        event = moment.event_id
        moment.unlink()
        return self.load(event.id)

    @api.model
    def shift(self, moment_id, seen, minutes):
        """Everything from this line on starts later (or earlier), up to the end of that day.

        `seen` is the time the page showed. If it isn't true any more, somebody else was faster, or it was a second tap: then nothing moves.
        The line before gets longer if it ended just when this one began: that is what "we are running late" means.
        """
        moment = self._moment(moment_id)
        event, minutes = moment.event_id, int(minutes)
        if minutes not in SHIFTS:
            raise UserError(self.env._("Choose one of the times on the page."))
        if moment.start.isoformat() != seen:
            return {"moved": 0, "undo": [], "plan": self.load(event.id)}
        moments = event.plan_moment_ids.sorted(lambda one: (one.start, one.id))
        days = days_of([(one.start, one.minutes) for one in moments], zone_of(event))
        place = moments.ids.index(moment.id)
        later = moments.browse([one.id for one, day in zip(moments, days) if day == days[place]]) & moments[place:]
        was = {one: (one.start, one.minutes) for one in moments}
        for before in moments[:place] - later:
            # Never down to nothing: a line without a length lasts until the next one, and that is something else.
            if before.minutes and before.start + timedelta(minutes=before.minutes) == moment.start and before.minutes + minutes > 0:
                before.minutes += minutes
        for one in later:
            one.start += timedelta(minutes=minutes)
        undo = [{"id": one.id, "start": start.isoformat(), "minutes": length, "start_now": one.start.isoformat(), "minutes_now": one.minutes}
                for one, (start, length) in was.items() if (one.start, one.minutes) != (start, length)]
        return {"moved": len(later), "undo": undo, "plan": self.load(event.id)}

    @api.model
    def undo_shift(self, event_id, lines):
        """Put every line back to the start and the length it had. Moving everything by the same minutes the other way isn't the same: lines may have
        passed each other, or midnight.

        `lines` is what `shift` answered. If one of them isn't any more as `shift` left it, somebody else was here since: then nothing changes.
        """
        event = self._event(event_id)
        moments = {moment.id: moment for moment in event.plan_moment_ids}
        try:
            back = [(moments.get(int(line["id"])), (line["start_now"], int(line["minutes_now"])),
                     {"start": datetime.strptime(line["start"], "%Y-%m-%dT%H:%M:%S"), "minutes": int(line["minutes"])}) for line in lines]
        except (KeyError, TypeError, ValueError):
            raise UserError(self.env._("This can't be undone any more.")) from None
        if any(not moment or (moment.start.isoformat(), moment.minutes) != now_there for moment, now_there, _was in back):
            return {"moved": 0, "plan": self.load(event.id)}
        for moment, _now_there, was in back:
            moment.write(was)
        return {"moved": len(back), "plan": self.load(event.id)}

    # ---- where the first lines come from ----------------------------------------------------------------------------------------------

    @api.model
    def day_choices(self, event_id):
        event = self._event(event_id)
        lists = self.env["event.plan.checklist"].search([("moment_ids", "!=", False)])
        return {
            "earlier": [{
                "source": "event", "id": other.id, "name": other.name,
                "says": "%s · %s" % (self._day(local(other.date_begin, zone_of(other)).date()), self._lines(len(other.plan_moment_ids))),
            } for other in self._earlier(event, "plan_moment_ids")],
            "lists": [{"source": "checklist", "id": one.id, "name": one.name, "says": self._lines(one.moment_count)} for one in lists],
        }

    @api.model
    def _lines(self, count):
        return self.env._("One line") if count == 1 else self.env._("%s lines", count)

    @api.model
    def fill_day(self, event_id, source, source_id):
        event = self._event(event_id)
        record = self._source(source, source_id)
        if event.plan_moment_ids:
            raise UserError(self.env._("This day already has lines."))
        if source == "event":
            self._day_like(event, record)
        else:
            zone = zone_of(event)
            begin, end = local(event.date_begin, zone), local(event.date_end, zone)
            for line in record.moment_ids:
                away = timedelta(minutes=-line.minutes if line.side.startswith("before") else line.minutes)
                self.env["event.plan.moment"].create({
                    "event_id": event.id, **self.env["event.plan.moment"]._at((end if line.side.endswith("end") else begin) + away, zone), "minutes": line.lasts,
                    "name": line.name, "who": line.who, "place": line.place, "note": line.note, "team_only": line.team_only,
                })
        return self.load(event.id)

    # ---- the link ---------------------------------------------------------------------------------------------------------------------

    @api.model
    def _show_link(self, link):
        event = link.event_id
        zone, (address, known) = zone_of(event), link._address()
        return {
            "site": address, "address": known, "url": link._url(), "picture": link._picture(), "print": "/event-day/code/%s" % event.id,
            "open": bool(link._find_event(link.key)), "until": self._day(local(event.date_end + timedelta(days=DAYS_AFTER), zone).date()),
        }

    @api.model
    def new_link(self, event_id):
        """The first link, or another one. The old one opens nothing from now on."""
        event = self._event(event_id)
        links = self.env["event.plan.link"].sudo()  # nobody writes keys by hand, so nobody has the right to: this is the only way to a new one
        links.search([("event_id", "=", event.id)]).unlink()
        links.create({"event_id": event.id})
        return self.load(event.id)

    @api.model
    def stop_link(self, event_id):
        event = self._event(event_id)
        self.env["event.plan.link"].sudo().search([("event_id", "=", event.id)]).unlink()
        return self.load(event.id)

    # ---- what crew and partners see ---------------------------------------------------------------------------------------------------

    @api.model
    def _for_everybody(self, event):
        """The page without a login. Only what is named here leaves the house: no phone numbers, and no line that is only for the team.

        Times are given twice: in words, in the time of the event, and in seconds, so that the page can count without trusting the phone's clock.
        """
        zone, cancelled = zone_of(event), event.kanban_state == "cancel"
        public = event.plan_moment_ids.filtered(lambda moment: not moment.team_only and not cancelled)
        moments = public.sorted(lambda moment: (moment.start, moment.id))
        days = days_of([(moment.start, moment.minutes) for moment in moments], zone)
        ends, moment_now = self._ends(moments, days, event), now()
        first, last, here = local(event.date_begin, zone), local(event.date_end, zone), local(moment_now, zone)
        several = len(set(days)) > 1 or last - first > timedelta(days=1)
        return {
            "name": event.name,
            "place": event.address_id.name or "",
            "day": self._days_in_words(first.date(), last.date() if several else first.date()),
            "cancelled": cancelled,
            "everybody": self.env._(EVERYBODY),
            "in_days": (first.date() - here.date()).days,
            "now": self._seconds(moment_now),
            "clock": self._clock(here),
            "zone_minutes": round((here - moment_now).total_seconds() / 60),
            "lines": [{
                "name": moment.name,
                "who": moment._names(moment.who),
                "place": moment.place or "",
                "note": moment.note or "",
                "time": self._clock(local(moment.start, zone)),
                "until": self._clock(local(finish, zone)) if moment.minutes else "",
                "from": self._seconds(moment.start),
                "to": self._seconds(finish),
                "day": self._days_in_words(day, day) if several else "",
            } for moment, day, finish in zip(moments, days, ends)],
            "steps": self._steps(moments, ends, moment_now),  # places in the lines above, nothing else
        }

    @api.model
    def _days_in_words(self, first, last):
        if first == last:
            return format_date(self.env, first, date_format="EEEE, MMMM d")
        return "%s – %s" % (format_date(self.env, first, date_format="EEE, MMM d"), format_date(self.env, last, date_format="EEE, MMM d"))

    @api.model
    def _seconds(self, moment):
        return round((moment - datetime(1970, 1, 1)).total_seconds())
