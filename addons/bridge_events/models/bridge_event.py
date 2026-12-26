"""The way from Enterprise, for events. An event with time slots is here once for each of them, and everybody who signed up comes along."""
from collections import defaultdict
from datetime import timedelta

from odoo import _, api, fields, models

from .event import AHEAD, KEEP

MAIN = ("main_registration_id", "=", False)  # leaves out the second, third and fourth person on a ticket for four, see _there in bridge_guest.py


class DoorEvent(models.Model):
    _inherit = "door.event"

    @api.model
    def _window(self):
        """From a few days ago until some weeks ahead: these events are here. As text, because that is how Enterprise says a time."""
        now = fields.Datetime.now()
        return str(now - timedelta(days=KEEP)), str(now + timedelta(days=AHEAD))

    @api.model
    def _there(self, domain):
        """Events of Enterprise, in our own words: {number: {time slot: values}}. An event that is not for the door has no time slots: it is
        cancelled, or long over, or too far ahead."""
        ask = self.env["staff.bridge.enterprise"]._ask
        names = ["name", "date_begin", "date_end", "address_id", "kanban_state", "is_multi_slots", "seats_limited", "seats_max"]
        rows = ask("event.event", "search_read", domain=domain, fields=names)
        ours, times, tickets = [("event_id", "in", [row["id"] for row in rows])], defaultdict(list), defaultdict(list)
        if any(row["is_multi_slots"] for row in rows):
            for slot in ask("event.slot", "search_read", domain=ours, fields=["event_id", "start_datetime", "end_datetime"]):
                times[slot["event_id"][0]].append((slot["id"], slot["start_datetime"], slot["end_datetime"]))
        if rows:
            for kind in ask("event.event.ticket", "search_read", domain=ours, fields=["event_id", "name", "seats_max", "entry_limit"]):
                tickets[kind["event_id"][0]].append({"id": kind["id"], "name": kind["name"], "places": kind["seats_max"], "seats": max(kind["entry_limit"], 1)})
        first, last = self._window()
        there = {}
        for row in rows:
            slots = times[row["id"]] if row["is_multi_slots"] else [(0, row["date_begin"], row["date_end"])]
            there[row["id"]] = {
                slot: {
                    "name": row["name"], "start": start, "stop": stop, "place": row["address_id"] and row["address_id"][1],
                    "places": row["seats_max"] if row["seats_limited"] else 0, "tickets": tickets[row["id"]]}
                for slot, start, stop in slots if row["kanban_state"] != "cancel" and stop >= first and start <= last}
        return there

    def _news(self, values):
        """What is different over there. Without a record of ours, that is everything."""
        ours = {name: str(self[name]) if name in ("start", "stop") else self[name] for name in values}
        return {name: value for name, value in values.items() if (value or False) != (ours[name] or False)}

    def _stays(self):
        """An event that was deleted over there, and people are inside: who came, came. Neither does it leave with many guests at once."""
        return self.guest_ids._gone() != self.guest_ids

    def _kept(self, number):
        return _("Event %s isn't in Enterprise any more. It is kept here, because of its guests", number)

    @api.model
    def _bridge_in(self, number):
        """Enterprise -> Community: one event with its time slots and all its guests. However many guests there are, it is one job."""
        guests, events = self.env["door.guest"], self.search([("bridge_event", "=", number)])
        there, here = self._there([("id", "=", number)]), {event.bridge_slot: event for event in events}
        if number not in there and events._stays():
            return self._kept(number)

        slots = there.get(number) or {}
        for slot, values in slots.items():
            if slot in here:
                here[slot].write(here[slot]._news(values))
            else:
                here[slot] = self.create({**values, "bridge_event": number, "bridge_slot": slot})
        if slots:
            known, new = {guest.bridge_guest: guest for guest in events.guest_ids if guest.bridge_guest}, []
            for row in guests._there([("event_id", "=", number), MAIN]):
                event = here.get(row["slot"]) or here.get(0)
                if not event:
                    continue  # for a time slot that is over, or still far away
                guest = known.pop(row["number"], None) or guests._find(row)
                news = guest._news(row, event)
                if guest:
                    guest.write(news)
                else:
                    new.append(news)
            guests.create(new)
            guests.concat(known.values())._gone().unlink()
        for slot in here.keys() - slots.keys():
            # What is over leaves by itself, a few days later. And first, every arrival has to be in Enterprise.
            if here[slot].stop > fields.Datetime.now() and not any(here[slot].guest_ids.mapped("bridge_changed")):
                here[slot].unlink()
        events = self.search([("bridge_event", "=", number)])
        events._tell_phones()
        return _("Event %(number)s: %(count)s guests", number=number, count=len(events.guest_ids)) if slots else _("Event %s isn't for the door", number)

    @api.model
    def _bridge_compare(self):
        """The safety net, for both directions: one job for each event that differs, and one for each arrival that didn't get through."""
        jobs, guests, (first, last) = self.env["staff.bridge.job"], self.env["door.guest"], self._window()
        slots = self._there([("date_end", ">=", first), ("date_begin", "<=", last)])
        there = {(number, slot): values for number, each in slots.items() for slot, values in each.items()}
        here = {(event.bridge_event, event.bridge_slot): event for event in self.search([("stop", ">=", first), ("start", "<=", last)])}
        different = {key[0] for key in there.keys() | here.keys() if key not in there or key not in here or here[key]._news(there[key])}

        known = {guest.bridge_guest: guest for event in here.values() for guest in event.guest_ids if guest.bridge_guest}
        for row in guests._there([("event_id", "in", list({number for number, slot in there})), MAIN]) if there else []:
            guest, event = known.pop(row["number"], None) or guests._find(row), here.get((row["event"], row["slot"])) or here.get((row["event"], 0))
            if event and guest._news(row, event):
                different.add(row["event"])
        different |= {guest.event_id.bridge_event for guest in guests.concat(known.values())._gone()}
        # What was deleted over there and stays here on purpose: the queue says so once, and from then on it is nothing that has to be put right.
        gone = {number for number, slot in here} - slots.keys()
        gone -= self._there([("id", "in", list(gone))]).keys() if gone else set()
        for number in gone:
            said = jobs.search_count([("kind", "=", "event"), ("number", "=", number), ("result", "=", self._kept(number))], limit=1)
            if said and self.search([("bridge_event", "=", number)])._stays():
                different.discard(number)
        for number in different:
            jobs._add_work("in", "event", number, once=True)

        changed = guests.search([("bridge_changed", "=", True)])
        for guest in changed:
            jobs._add_work("out", "guest", guest.id, once=True)
        # Enterprise has just answered, so what waited for it can go now, and not only in half an hour.
        jobs.search([("kind", "in", ["event", "guest"]), ("state", "=", "waiting")]).next_try = fields.Datetime.now()
        return len(different) + len(changed)
