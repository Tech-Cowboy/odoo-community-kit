from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

ME = 7  # the bridge user over there


class Enterprise:
    """A stand-in for Enterprise: just enough of its API, without a network."""

    def __init__(self):
        self.slots, self.roles, self.last = {}, {1: "Greenhouse"}, 100

    def plan(self, by=2, **values):
        self.last += 1
        self.slots[self.last] = {"id": self.last, "name": "", "role_id": 1, "resource_ids": [], "state": "2_published", "create_uid": by, **values}
        return self.last

    def matches(self, row, domain):
        tests = {"=": lambda a, b: a == b, ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b, "not in": lambda a, b: a not in b}
        return all(tests[how](row[name], value) for name, how, value in domain)

    def __call__(self, _self, model, method, **values):
        if (model, method) == ("res.users", "context_get"):
            return {"uid": ME}
        if model == "planning.role":
            if method == "create":
                self.roles[max(self.roles) + 1] = values["vals_list"][0]["name"]
                return [max(self.roles)]
            return [number for number, name in self.roles.items() if name.lower() == values["domain"][0][2].lower()]
        if method == "create":
            return [self.plan(by=ME, **values["vals_list"][0])]
        if method == "write":
            return [self.slots[number].update(values["vals"]) for number in values["ids"]]
        if method == "unlink":
            return [self.slots.pop(number) for number in values["ids"]]
        rows = [row for row in self.slots.values() if self.matches(row, values["domain"])]
        if method == "search":
            return [row["id"] for row in rows]
        return [{**row, "role_id": [row["role_id"], self.roles[row["role_id"]]], "create_uid": [row["create_uid"], ""]} for row in rows]


@tagged("post_install", "-at_install")
class TestShifts(TransactionCase):

    def setUp(self):
        super().setUp()
        self.there = Enterprise()
        ask = self.there
        self.startPatcher(patch.object(self.registry["staff.bridge.enterprise"], "_ask", lambda *args, **values: ask(*args, **values)))
        self.shifts, self.jobs = self.env["staff.shift"], self.env["staff.bridge.job"]
        self.jobs.search([]).unlink()
        self.shifts.with_context(from_bridge=True).search([]).unlink()
        self.owen, self.lena = self.env["hr.employee"].create([{"name": "Owen"}, {"name": "Lena"}])
        self.start = fields.Datetime.now().replace(microsecond=0) + timedelta(days=2)
        self.times = {"start_datetime": str(self.start), "end_datetime": str(self.start + timedelta(hours=8))}

    def run_queue(self):
        for job in self.jobs.search([("state", "=", "waiting")], order="id"):
            job._run()
            self.assertEqual(job.state, "done", job.result)

    def arrive(self, **values):
        slot = self.there.plan(**self.times, **values)
        self.jobs._add_work("in", "shift", slot)
        self.run_queue()
        return slot, self.shifts.search([("bridge_slot", "=", slot)])

    def test_people_go_back_as_text_only(self):
        slot, shift = self.arrive(name="Water everything")
        self.assertEqual((shift.name, shift.note, shift.planned), ("Greenhouse", "Water everything", True))
        shift.write({"needed": 2, "employee_ids": [(4, self.owen.id)]})
        self.run_queue()
        self.assertEqual(self.there.slots[slot]["name"], "[Owen, 1 open] Water everything")
        self.assertEqual(self.there.slots[slot]["resource_ids"], [])

    def test_both_sides_change(self):
        slot, shift = self.arrive(name="Old note")
        later = self.start + timedelta(hours=9)
        self.there.slots[slot]["name"] = "New note"
        shift.stop = later
        self.run_queue()
        self.jobs._add_work("in", "shift", slot)
        self.run_queue()
        self.assertEqual((shift.note, shift.stop), ("New note", later))
        self.assertEqual((self.there.slots[slot]["name"], self.there.slots[slot]["end_datetime"]), ("New note", str(later)))

    def test_drafts_and_assigned_shifts_stay_away(self):
        self.assertFalse(self.arrive(state="1_draft")[1])
        self.assertFalse(self.arrive(resource_ids=[5])[1])

    def test_made_here(self):
        shift = self.shifts.create({"name": "Deliveries", "start": self.start, "stop": self.start + timedelta(hours=2), "employee_ids": [(4, self.lena.id)]})
        self.run_queue()
        row = self.there.slots[shift.bridge_slot]
        self.assertEqual((row["name"], self.there.roles[row["role_id"]]), ("[Lena]", "Deliveries"))
        # An earlier try broke off before the number got here: nothing is entered twice, from either side.
        slot = shift.bridge_slot
        shift.with_context(from_bridge=True).bridge_slot = 0
        self.jobs._add_work("in", "shift", slot)
        self.jobs._add_work("out", "shift", shift.id)
        self.run_queue()
        self.assertEqual((shift.bridge_slot, len(self.there.slots), self.shifts.search_count([])), (slot, 1, 1))
        shift.unlink()
        self.run_queue()
        self.assertFalse(self.there.slots)

    def test_planned_ones_are_deleted_there(self):
        slot, shift = self.arrive()
        with self.assertRaises(UserError):
            shift.unlink()
        del self.there.slots[slot]
        self.assertEqual(self.shifts._bridge_compare(), 1)
        self.run_queue()
        self.assertFalse(shift.exists())

    def test_many_missing_at_once_are_kept(self):
        for _ in range(21):
            self.arrive()
        self.there.slots.clear()
        self.shifts._bridge_compare()
        self.shifts._bridge_compare()
        self.assertEqual(self.shifts.search_count([]), 21)
        self.assertEqual(self.jobs.search_count([("state", "=", "failed")]), 1)

    def test_signing_up(self):
        _slot, shift = self.arrive()
        user = new_test_user(self.env, "owen_shift", groups="base.group_user")
        self.owen.user_id = user
        mine = shift.with_user(user)
        with self.assertRaises(UserError):
            mine.action_take()
        shift.is_open = True
        mine.action_take()
        self.assertEqual(shift.employee_ids, self.owen)
        mine.action_drop()
        self.assertFalse(shift.employee_ids)
        shift.employee_ids = self.owen
        with self.assertRaises(UserError):
            mine.action_drop()
        with self.assertRaises(ValidationError):
            shift.employee_ids = self.owen | self.lena

    def test_a_change_while_sending_is_kept(self):
        shift = self.env["staff.shift"].create({"name": "Greenhouse", "start": self.start, "stop": self.start + timedelta(hours=8)})
        jobs = self.jobs.search([("number", "=", shift.id), ("kind", "=", "shift")])
        shift.note = "First"
        waiting = self.jobs.search([("number", "=", shift.id), ("kind", "=", "shift"), ("state", "=", "waiting")])
        self.assertGreater(len(waiting), len(jobs), "Every change has its own job")
        original = type(shift)._bridge_out

        def changed_meanwhile(model, number):
            result = original(model, number)
            model.browse(number).with_context(from_bridge=False).note = "Second"
            return result

        with patch.object(type(shift), "_bridge_out", changed_meanwhile):
            waiting[0]._run()
        self.assertEqual(set(waiting.mapped("state")), {"done"}, "The ones before went along")
        self.run_queue()
        self.assertEqual([row["name"] for row in self.there.slots.values()], ["Second"])
