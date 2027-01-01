"""Several rows at once: each as if its button had been pressed alone, and one that doesn't work holds up none of the others."""
import json
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tools.json import json_default

from .common import PAGE, ManagerCase, NoPhone


class NoPhoneMany(NoPhone):
    _module = None
    _name = "manager.part.no_phone_many"
    _inherit = ["manager.part"]
    _description = "Contacts without a phone number, several at once"

    def _buttons(self, partner):
        many = {"fill": "Filled in: %(count)s.", "who": "Given to %(who)s: %(count)s."}
        return [{**button, "many": many[button["name"]]} if button["name"] in many else button for button in super()._buttons(partner)]

    def _do_fill(self, partner, given):
        if partner.name == "Broken":
            partner.phone = "555-0199"
            raise UserError("Not this one")
        return super()._do_fill(partner, given)


@tagged("post_install", "-at_install")
class TestSeveral(ManagerCase):
    def setUp(self):
        super().setUp()
        self.add_part(NoPhoneMany)
        self.addCleanup(self.remove_part, NoPhoneMany._name)
        self.people = self.env["res.partner"].create([{"name": name, "ref": "waits"} for name in ("Ada", "Bo", "Broken", "Cy", "Di", "Ed")])
        self.name = NoPhoneMany._name

    def rows(self, *records, who="dana"):
        shown = {row["id"]: row for area in self.by(who).show(self.name)["areas"] for part in area["parts"] if part["name"] == self.name for row in part["rows"]}
        return [[record.id, shown[record.id]["seen"]] for record in records]

    def test_more_rows_for_the_one_part(self):
        self.assertEqual(len(self.part("dana", "no_phone_many")["rows"]), 4)
        self.assertEqual(len(self.rows(*self.people)), 6)

    def test_one_that_does_not_work_holds_up_nobody(self):
        ada, bo, broken, cy, *_more = self.people
        rows = self.rows(ada, bo, broken, cy)
        self.as_a_colleague("owen", bo, {"function": "Gardener"})
        cy.phone = "555-0111"
        result = self.by("dana").answer_many(self.name, rows, "fill")
        self.assertEqual((result["say"], result["gone"]), ("Filled in", [ada.id]), "For one alone, its own words")
        self.assertEqual({one["id"]: one["say"] for one in result["failed"]}, {
            bo.id: "This has changed since you opened the page. Please look at it once more.", broken.id: "Not this one", cy.id: result["failed"][1]["say"]})
        self.assertFalse(broken.phone, "What didn't work has left nothing behind")
        self.assertFalse(bo.phone)

    def test_undo_all_of_it(self):
        ada, bo, _broken, cy, *_more = self.people
        result = self.by("dana").answer_many(self.name, self.rows(ada, bo, cy), "fill")
        self.assertEqual((result["say"], result["failed"], len(result["undo"])), ("Filled in: 3.", [], 3))
        rows = json.loads(json.dumps(result["undo"], default=json_default))
        with self.assertRaisesRegex(UserError, "isn't on your page"):
            self.by("dana").undo_many("res.partner", rows, "fill")
        self.as_a_colleague("owen", bo, {"function": "Gardener"})
        again = self.by("dana").undo_many(self.name, rows, "fill")
        self.assertEqual((again["say"], [one["id"] for one in again["failed"]]), ("Undone. 2 wait again.", [bo.id]))
        self.assertEqual([bool(one.phone) for one in (ada, bo, cy)], [False, True, False])

    def test_only_what_is_meant_for_several(self):
        """A button that needs a look at each single one can't be pressed for many, also not over the API."""
        rows = self.rows(*self.people[:2])
        result = self.by("dana").answer_many(self.name, rows, "ask", "Why")
        self.assertEqual((result["say"], len(result["failed"]), self.people[0].phone), ("", 2, False))
        for button in ("secret", "unlink"):
            self.assertEqual(len(self.by("dana").answer_many(self.name, rows, button)["failed"]), 2)
        with self.assertRaisesRegex(UserError, "Only managers"):
            self.by("lena").answer_many(self.name, rows, "fill")

    def test_one_person_for_all_of_them(self):
        ada, bo, *_more = self.people
        numbers = [ada.id, bo.id]
        people = self.by("dana").people(self.name, numbers)["people"]
        owen = self.users["owen"]
        self.assertIn(owen.id, [person["id"] for person in people])
        result = self.by("dana").answer_many(self.name, self.rows(ada, bo), "who", owen.id)
        self.assertEqual((result["say"], ada.user_id, bo.user_id), ("Given to Owen Test: 2.", owen, owen))
        result = self.by("dana").answer_many(self.name, self.rows(self.people[3]), "who", 999999)
        self.assertEqual((result["say"], len(result["failed"])), ("", 1))

    # ------------------------------------------------------------ with the real apps
    def many(self, name, records, button, given=None, who="dana"):
        """Press for all of them, compare, take it back, and it waits as before."""
        name = f"manager.part.{name}"
        shown = [row for area in self.by(who).show(name)["areas"] for part in area["parts"] if part["name"] == name for row in part["rows"]]
        rows = [[row["id"], row["seen"]] for row in shown if row["id"] in records.ids]
        self.assertEqual(len(rows), len(records))
        result = self.by(who).answer_many(name, rows, button, given)
        self.assertFalse(result["failed"])
        undo = self.by(who).undo_many(name, json.loads(json.dumps(result["undo"], default=json_default)), button) if result["undo"] else None
        return result, undo

    def test_tasks(self):
        self.needs("project.task")
        project = self.env["project.project"].create({"name": "Spring", "privacy_visibility": "employees"})
        tasks = self.env["project.task"].create([{"name": name, "project_id": project.id, "user_ids": False} for name in ("Pots", "Soil", "Signs")])
        owen = self.users["owen"]
        result, undo = self.many("free_tasks", tasks, "give", owen.id)
        self.assertEqual((result["say"], len(result["gone"])), ("Given to Owen Test: 3 tasks.", 3))
        self.assertEqual(undo["say"], "Undone. 3 wait again. Whoever had heard of it got a message.")
        self.assertFalse(tasks.user_ids)
        tasks.write({"date_deadline": fields.Datetime.now() - timedelta(days=2), "user_ids": owen.ids})
        late = tasks.mapped("date_deadline")
        result, undo = self.many("late_tasks", tasks, "tomorrow")
        self.assertEqual((result["say"], undo["say"]), ("For tomorrow now: 3 tasks.", "Undone. 3 wait again."))
        self.assertEqual(tasks.mapped("date_deadline"), late)

    def test_time_off_that_needs_two(self):
        """The first yes of two: the page doesn't say that it is approved."""
        self.needs("hr.leave")
        kind = self.env["hr.work.entry.type"].create({"name": "Vacation", "code": "TESTV", "count_as": "absence", "requires_allocation": False,
                                                      "leave_validation_type": "both", "request_unit": "day"})
        kim = self.join("kim", PAGE)  # gives the first yes, and has no other right in Time Off
        team, day = [self.employee(who, leave_manager_id=kim.id) for who in ("lena", "owen")], fields.Date.today() + timedelta(days=20)
        day += timedelta(days=(7 - day.weekday()) % 7)
        one_yes = kind.copy({"name": "Free", "code": "TESTF", "leave_validation_type": "manager"})

        def ask(one, what, later=0):  # themselves: what a manager writes down counts right away
            one.user_id.group_ids += self.env.ref("hr_holidays.group_hr_holidays_employee")
            return self.env["hr.leave"].with_user(one.user_id).create({
                "employee_id": one.id, "work_entry_type_id": what.id, "request_date_from": day + timedelta(days=later), "request_date_to": day + timedelta(days=later)}).sudo()
        leaves = ask(team[0], kind) + ask(team[1], kind)
        result, undo = self.many("time_off", leaves, "approve", who="kim")
        self.assertEqual(result["say"], "Your yes is in for 2. Somebody from HR has to approve them as well.")
        self.assertEqual((result["gone"], leaves.mapped("state"), undo), (leaves.ids, ["validate1"] * 2, None), "It waits for HR now, and only HR can take a yes back")
        mixed = ask(team[0], kind, 1) + ask(team[1], one_yes, 1)
        self.assertEqual(self.many("time_off", mixed, "approve", who="kim")[0]["say"],
                         "Time off approved: 1. Your yes is in for 1. Somebody from HR has to approve them as well.")

    def test_deliveries_and_leads(self):
        self.needs("purchase.order", "crm.lead")
        product = self.env["product.product"].create({"name": "Pots", "type": "consu"})
        shops = self.env["res.partner"].create([{"name": "Shop one"}, {"name": "Shop two"}])
        line = (0, 0, {"product_id": product.id, "product_qty": 3, "price_unit": 2, "date_planned": fields.Datetime.now() - timedelta(days=1)})
        orders = self.env["purchase.order"].create([{"partner_id": shop.id, "order_line": [line]} for shop in shops])
        orders.button_confirm()
        result, _undo = self.many("deliveries", orders, "tomorrow")
        self.assertEqual(result["say"], "Expected tomorrow now: 2.")
        leads = self.env["crm.lead"].create([{"name": name, "user_id": False} for name in ("Hedge", "Wreaths")])
        result, _undo = self.many("leads", leads, "take")
        self.assertEqual(result["say"], "Yours now: 2 leads.")
        self.assertFalse(leads.user_id)
