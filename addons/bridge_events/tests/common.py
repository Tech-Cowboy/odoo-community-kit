from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests import TransactionCase, new_test_user

from odoo.addons.staff_bridge.models.enterprise import EnterpriseError

LINKS = {"address_id": "res.partner", "partner_id": "res.partner", "event_id": "event.event", "event_slot_id": "event.slot",
         "event_ticket_id": "event.event.ticket", "main_registration_id": "event.registration"}
TESTS = {"=": lambda a, b: a == b, "in": lambda a, b: a in b, ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b}


class Enterprise:
    """A stand-in for Enterprise: just enough of its API, without a network. What it does with a ticket for several people is what Odoo's
    own event app does: a registration of its own for everybody but the last one, who closes the ticket."""

    def __init__(self):
        self.rows, self.last, self.down, self.asked = {}, 100, False, []

    def add(self, model, **values):
        self.last += 1
        self.rows.setdefault(model, {})[self.last] = {"id": self.last, "name": "", **values}
        return self.last

    def event(self, name="Orchid show", start=-1, hours=5, **values):
        first = fields.Datetime.now() + timedelta(hours=start)
        return self.add("event.event", **{
            "name": name, "date_begin": str(first), "date_end": str(first + timedelta(hours=hours)), "address_id": False,
            "kanban_state": "normal", "is_multi_slots": False, "seats_limited": False, "seats_max": 0, **values})

    def slot(self, event, start, hours=1):
        first = fields.Datetime.now() + timedelta(hours=start)
        return self.add("event.slot", event_id=event, start_datetime=str(first), end_datetime=str(first + timedelta(hours=hours)))

    def ticket(self, event, name="Adult", seats=0, places=0):
        return self.add("event.event.ticket", event_id=event, name=name, entry_limit=seats, seats_max=places)

    def guest(self, event, name="Anneke de Vries", **values):
        return self.add("event.registration", **{
            "event_id": event, "name": name, "partner_id": False, "event_slot_id": False, "event_ticket_id": False, "state": "open",
            "barcode": f"T{self.last}", "date_closed": False, "main_registration_id": False, "email": "guest@example.example", **values})

    def limit(self, row):
        return self.rows["event.event.ticket"][row["event_ticket_id"]]["entry_limit"] if row["event_ticket_id"] else 0

    def came(self, row):
        return [one for one in self.rows["event.registration"].values() if one["main_registration_id"] == row["id"] and one["state"] == "done"]

    def left(self, row):
        limit = self.limit(row)
        return limit - len(self.came(row)) if limit > 1 and not row["main_registration_id"] and row["state"] != "done" else 0

    def __call__(self, model, method, **values):
        if self.down:
            raise EnterpriseError("Enterprise did not answer (ConnectionError). Check the address.")
        self.asked.append((model, method, values))
        rows = self.rows.setdefault(model, {})
        if method == "create":
            return [self.guest(one["event_id"], **{name: value for name, value in one.items() if name != "event_id"}) for one in values["vals_list"]]
        if method != "search_read":
            return [getattr(self, method)(rows[number], **values) for number in values["ids"]]
        found = [row for row in rows.values() if all(TESTS[how](row[name], value) for name, how, value in values["domain"])]
        return [{"id": row["id"], **{name: self.read(row, name) for name in values["fields"]}} for row in found]

    def read(self, row, name):
        if name in LINKS:
            return [row[name], self.rows[LINKS[name]][row[name]]["name"]] if row[name] else False
        return {"ticket_entry_limit": self.limit, "remaining_entries": self.left}.get(name, lambda row: row[name])(row)

    def write(self, row, vals, **_ids):
        row.update(vals)

    def action_attend_event(self, row, **_ids):
        if self.left(row) > 1:
            self.guest(row["event_id"], row["name"], event_ticket_id=row["event_ticket_id"], main_registration_id=row["id"], state="done")
        else:
            row.update(state="done", date_closed=row["date_closed"] or str(fields.Datetime.now()))

    def action_cancel_last_sub_registration(self, row, **_ids):
        self.came(row)[-1]["state"] = "cancel"

    def action_confirm_and_reset(self, row, **_ids):
        row.update(state="open", date_closed=False)


class DoorCase(TransactionCase):

    def setUp(self):
        super().setUp()
        self.there = Enterprise()
        ask = self.there
        self.startPatcher(patch.object(self.registry["staff.bridge.enterprise"], "_ask", lambda _self, *args, **values: ask(*args, **values)))
        self.events, self.guests, self.jobs = self.env["door.event"], self.env["door.guest"], self.env["staff.bridge.job"]
        self.jobs.search([]).unlink()
        self.events.search([]).unlink()
        self.lena = new_test_user(self.env, "lena_door", groups="base.group_user,bridge_events.group_door", name="Lena")
        self.theo = new_test_user(self.env, "theo_door", groups="base.group_user", name="Theo")

    def run_queue(self, state="done"):
        for job in self.jobs.search([("state", "=", "waiting")], order="id"):
            job._run()
            self.assertEqual(job.state, state, job.result)

    def hook(self, model, number):
        """Something was changed over there, and the webhook tells us."""
        self.jobs._add_work("in", {"event.event": "event", "event.registration": "guest"}[model], number)
        self.run_queue()

    def arrive(self, event):
        """An event comes over with everything that belongs to it."""
        self.hook("event.event", event)
        return self.events.search([("bridge_event", "=", event)])

    def ours(self, registration, user=None):
        return self.guests.search([("bridge_guest", "=", registration)]).with_user(user or self.lena)

    def theirs(self, number, model="event.registration"):
        return self.there.rows[model][number]
