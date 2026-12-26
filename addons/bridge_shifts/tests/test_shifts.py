import re
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.bridge_base.tests.company import check_companies

ME = 7  # the bridge user over there


def like(name, pattern):
    """How the database reads =ilike: % is anything, _ is any letter, and a backslash before them takes that away."""
    parts = re.findall(r"\\.|.", pattern, re.S)
    return re.fullmatch("".join({"%": ".*", "_": "."}.get(part, re.escape(part[-1])) for part in parts), name, re.I | re.S)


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
            return [number for number, name in self.roles.items() if like(name, values["domain"][0][2])]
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
        due = [("state", "=", "waiting"), ("next_try", "<=", fields.Datetime.now())]  # a text to somebody on the shift may wait for later
        for job in self.jobs.search(due, order="id"):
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

    def test_words_in_brackets_are_a_note(self):
        """Only what the bridge has put there comes off."""
        slot, shift = self.arrive(name="[Bring keys] Lock up at ten")
        self.assertEqual(shift.note, "[Bring keys] Lock up at ten")

        def over_there(text):
            self.there.slots[slot]["name"] = text
            self.jobs._add_work("in", "shift", slot)
            self.run_queue()
            self.run_queue()  # and what the bridge says to it
            return self.there.slots[slot]["name"], shift.note, self.shifts._bridge_compare()

        shift.employee_ids = self.owen
        self.run_queue()
        ours = ("[Owen] [Bring keys] Lock up at ten", "[Bring keys] Lock up at ten", 0)
        self.assertEqual(over_there("[Owen] [Bring keys] Lock up at ten"), ours)
        self.assertEqual(over_there("[Bring keys] Lock up at ten"), ours, "The names were taken away there")
        self.assertEqual(over_there("[Somebody else] [Bring keys] Lock up at ten"), ours, "The names were typed over there")
        self.owen.name = "Owen [nights]"  # a bracket in a name went back and forth for ever
        self.assertEqual(self.shifts._bridge_compare(), 1)
        self.run_queue()
        self.assertEqual((self.there.slots[slot]["name"], self.shifts._bridge_compare()), ("[Owen (nights)] [Bring keys] Lock up at ten", 0))
        shift.employee_ids = False
        self.run_queue()
        self.assertEqual((self.there.slots[slot]["name"], shift.note), ("[Bring keys] Lock up at ten",) * 2)

    def test_a_week_copied_there_brings_no_names(self):
        self.lena.active = False
        self.assertEqual(self.arrive(name="[Lena, Owen, 1 open] Water everything")[1].note, "Water everything")
        self.assertEqual(self.shifts._bridge_compare(), 1)
        self.run_queue()
        self.assertEqual([row["name"] for row in self.there.slots.values()], ["Water everything"])

    def test_nobody_chooses_the_number(self):
        """With it, a shift here would change any shift over there."""
        slot, shift = self.arrive(name="Water everything")
        manager = new_test_user(self.env, "manager", "hr.group_hr_user")
        shift, shifts = shift.with_user(manager), self.shifts.with_user(manager)
        values = {"name": "Greenhouse", "start": self.start, "stop": self.start + timedelta(hours=2)}
        for wrong in (lambda: shift.write({"bridge_slot": 7}), lambda: shifts.create({**values, "bridge_slot": 7}),
                      lambda: shifts.with_context(default_bridge_slot=7).create(values)):
            self.assertRaises(AccessError, wrong)
        shift.note, made = "Water it twice", shifts.create(values)
        self.run_queue()
        self.assertEqual((self.there.slots[slot]["name"], made.bridge_slot in self.there.slots), ("Water it twice", True))

    def test_another_company_sees_nothing(self):
        check_companies(self, self.arrive()[1])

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

    def test_a_role_with_signs_in_its_name(self):
        """They mean "anything" when a role is looked for by its name."""
        self.there.roles[2] = "Team AB"
        shifts = self.shifts.create([{"name": name, "start": self.start, "stop": self.start + timedelta(hours=2)} for name in ("Team A_", "team ab", "%")])
        self.run_queue()
        self.assertEqual([self.there.roles[self.there.slots[shift.bridge_slot]["role_id"]] for shift in shifts], ["Team A_", "Team AB", "%"])

    def test_deleted_and_added_again(self):
        """The old one waits a minute before it is deleted there. The new one must not take its place in the meantime."""
        values = {"name": "Greenhouse", "start": self.start, "stop": self.start + timedelta(hours=8)}
        shift = self.shifts.create(values)
        self.run_queue()
        old = shift.bridge_slot
        shift.unlink()
        self.jobs.search([("kind", "=", "shift_gone")]).next_try = fields.Datetime.now() + timedelta(minutes=1)  # as the safety net does it
        again = self.shifts.create(values)
        self.run_queue()
        self.assertEqual(sorted(self.there.slots), sorted([old, again.bridge_slot]))
        self.jobs.search([("kind", "=", "shift_gone")]).next_try = fields.Datetime.now()
        self.run_queue()
        self.jobs._add_work("in", "shift", old)  # the webhook that says so
        self.run_queue()
        self.assertEqual((list(self.there.slots), again.exists()), ([again.bridge_slot], again))

    def test_given_to_somebody_there_and_back(self):
        shift = self.shifts.create({"name": "Deliveries", "start": self.start, "stop": self.start + timedelta(hours=2)})
        self.run_queue()
        slot = shift.bridge_slot
        self.there.slots[slot]["resource_ids"] = [5]
        self.jobs._add_work("in", "shift", slot)
        self.run_queue()
        self.assertFalse(shift.exists())
        self.there.slots[slot]["resource_ids"] = []
        self.assertEqual(self.shifts._bridge_compare(), 1)
        self.run_queue()
        back = self.shifts.search([("bridge_slot", "=", slot)])
        self.assertEqual((back.name, back.planned, self.shifts._bridge_compare()), ("Deliveries", False, 0))
        # What is deleted here stays away, also while that waits, and when somebody decided to leave it there
        back.unlink()
        gone = self.jobs.search([("kind", "=", "shift_gone")])
        for state in ("waiting", "failed", "done"):
            gone.state = state
            self.jobs._add_work("in", "shift", slot)
            self.jobs.search([("kind", "=", "shift"), ("state", "=", "waiting")])._run()
            self.assertEqual((self.shifts.search_count([]), self.shifts._bridge_compare()), (0, 0), state)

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

    def test_somebody_left(self):
        slot, shift = self.arrive()
        shift.write({"employee_ids": [(4, self.owen.id)], "is_open": True})
        self.run_queue()
        user = new_test_user(self.env, "lena_shift", groups="base.group_user")
        self.lena.user_id = user
        past = self.shifts.with_context(from_bridge=True).create({
            "name": "Greenhouse", "start": "2026-01-05 09:00:00", "stop": "2026-01-05 13:00:00", "employee_ids": [(6, 0, self.owen.ids)]})
        self.owen.active = False
        self.assertEqual((shift.open_spots, self.shifts.search([("open_spots", ">", 0)])), (1, shift))
        self.assertEqual((past.open_spots, past._who()), (0, "Owen"), "who worked then stays")
        self.assertEqual(self.shifts._bridge_compare(), 1)  # Enterprise hears it, too
        self.run_queue()
        self.assertEqual(self.there.slots[slot]["name"], "")
        shift.with_user(user).action_take()
        self.assertEqual((shift._who_counts(), shift.open_spots), (self.lena, 0))

    def test_the_database_keeps_its_rules(self):
        """A rule gets lost without a word if something else in the class has the same name."""
        self.env.cr.execute("SELECT conname FROM pg_constraint WHERE conrelid = 'staff_shift'::regclass AND contype = 'c' ORDER BY conname")
        self.assertEqual([name for name, in self.env.cr.fetchall()], ["staff_shift_people", "staff_shift_times"])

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
