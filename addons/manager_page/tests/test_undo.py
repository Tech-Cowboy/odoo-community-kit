"""Undo means: as it was before. So these tests press a button and Undo, and compare every field of what was answered, and of what hangs on it.
From every state in which it can wait, because "it waits again" isn't enough: a request for prices that was sent is no draft."""
from datetime import date, datetime, timedelta

from freezegun import freeze_time

from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import ALL, PAGE, ManagerCase

NOW = "2026-06-10 15:00:00"
DIARY = {"write_date", "write_uid", "message_ids", "message_follower_ids", "website_message_ids", "duration_tracking"}  # what happened when stays written down
# what the app itself makes or moves along with the record. Nobody answers anything with these
BY_ITSELF = {"resource.calendar.leaves", "hr.employee", "stock.picking", "stock.move", "crm.lead"}


@tagged("post_install", "-at_install")
class TestUndo(ManagerCase):
    maxDiff = None

    def setUp(self):
        super().setUp()
        self.startClassPatcher(freeze_time(NOW))
        self.join("pat", PAGE, *ALL)

    def look(self, records):
        """Every field that is saved, who follows, and the activities in words: Odoo makes a new one instead of the one that it closed."""
        self.env.flush_all()
        self.env.invalidate_all()
        seen = {}
        for record in records:
            record = record.sudo()
            for name, field in record._fields.items():
                if name not in DIARY and (field.store or name == "message_partner_ids") and field.type != "binary":
                    seen[f"{record} {name}"] = set(record[name].ids) if field.relational else record[name]
            if "activity_ids" in record._fields:
                seen[f"{record} activity_ids"] = sorted((one.activity_type_id.id, one.user_id.id, str(one.date_deadline)) for one in record.activity_ids)
        return seen

    def there_and_back(self, name, record, button, given=None, with_it=lambda: (), stays=()):
        """Press, Undo, compare. with_it: what else a button may change, looked up each time. stays: what the app itself leaves there.

        In between, a second manager with the same rights tries to take it back, and somebody else changes one thing after the other of what
        the button has changed. Undo has to refuse each time."""
        def all_of_it():
            return [record, *with_it()]
        with self.subTest(part=name, button=button, record=record.display_name):
            before = self.look(all_of_it())
            self.later(*all_of_it(), seconds=-1)
            answer = self.press("dana", name, record, button, given)
            self.assertIn("undo", answer)
            between = self.look(all_of_it())
            self.assertNotEqual(between, before)
            with self.assertRaisesRegex(UserError, "Only Dana Test can take that back"):
                self.undo("pat", name, record, button, answer)
            changed = {what.rsplit(" ", 1)[0] for what in between | before if between.get(what) != before.get(what)}
            for other in all_of_it():
                if other == record or str(other) in changed and other._name not in BY_ITSELF:
                    here = self.env.cr.savepoint()
                    self.later(other)
                    with self.assertRaisesRegex(UserError, "changed (it )?since", msg=f"Undo writes over a change of {other}"):
                        self.undo("dana", name, record, button, answer)
                    here.close(rollback=True)
                    self.env.invalidate_all()
            self.undo("dana", name, record, button, answer)
            after = self.look(all_of_it())
            self.assertEqual({what: after.get(what) for what in after | before
                              if after.get(what) != before.get(what) and what.split()[-1] not in stays}, {}, "This isn't as it was")

    def test_time_off(self):
        self.needs("hr.leave")
        self.employee("dana")
        lena = self.employee("lena", leave_manager_id=self.users["dana"].id)
        self.users["lena"].group_ids += self.env.ref("hr_holidays.group_hr_holidays_employee")
        for day, who in enumerate(("hr", "manager", "both"), 15):
            kind = self.env["hr.work.entry.type"].create({
                "name": f"Vacation, {who}", "code": f"TEST{who}", "count_as": "absence", "requires_allocation": False, "leave_validation_type": who,
                "request_unit": "day", "create_calendar_meeting": False})  # Odoo keeps the meeting in the archive, and takes it out again with the next yes
            leave = self.env["hr.leave"].with_user(self.users["lena"]).create({
                "employee_id": lena.id, "work_entry_type_id": kind.id, "request_date_from": date(2026, 6, day), "request_date_to": date(2026, 6, day)})
            self.there_and_back("time_off", leave.sudo(), "approve", None, lambda: self.env["resource.calendar.leaves"].search([("resource_id", "=", lena.resource_id.id)]))

    def test_clocks(self):
        """A company without a country has Odoo's general rule for overtime: after eight hours, the rest is an attendance of its own."""
        self.needs("hr.attendance")
        self.env.company.country_id = False
        self.env.company.attendance_work_entry_type_id = self.env.ref("hr_work_entry.generic_work_entry_type_attendance")
        lena = self.employee("lena", date_version=date(2026, 1, 1), contract_date_start=date(2026, 1, 1))
        clock = self.env["hr.attendance"].create({"employee_id": lena.id, "check_in": datetime(2026, 6, 9, 13)})

        def hers():
            return self.env["hr.attendance"].search([("employee_id", "=", lena.id)])
        for out in ("2026-06-09T15:15", "2026-06-09T18:30"):
            self.there_and_back("clocks", clock, "out", out, lambda: [*hers(), lena])
        self.press("dana", "clocks", clock, "out", "2026-06-09T18:30")
        self.assertEqual(sorted(hers().mapped("worked_hours")), [2.5, 8], "And after Undo it can be answered again")

    def test_shifts(self):
        self.needs("week.schedule")
        lena, owen = self.employee("lena"), self.employee("owen")
        for needed, on, is_open in ((1, [], False), (2, owen.ids, True)):
            shift = self.shifts.create({"name": "Register", "start": datetime(2026, 6, 12, 14), "stop": datetime(2026, 6, 12, 22), "needed": needed,
                                        "is_open": is_open, "employee_ids": [(6, 0, on)]})
            self.there_and_back("shifts", shift, "put", lena.id)

    def test_expenses(self):
        self.needs("staff.cost")
        lena = self.employee("lena")
        cost = self.env["staff.cost"].with_user(self.users["lena"]).create({"name": "Straps", "price": 31.8, "note": "No receipt", "employee_id": lena.id})
        cost.action_send()
        self.there_and_back("expenses", cost.sudo(), "approve", stays=("answered_by_id", "answered_on"))  # the next answer writes over it

    def test_leads(self):
        self.needs("crm.lead")
        lena = self.users["lena"]
        lena.group_ids += self.env.ref("sales_team.group_sale_salesman")
        hers = self.env["crm.team"].create({"name": "Large gardens", "member_ids": [(6, 0, lena.ids)]})
        for team in (self.env["crm.team"], self.env["crm.team"].search([("id", "!=", hers.id)], limit=1), hers):
            lead = self.env["crm.lead"].create({"name": f"Pots, {team.name}", "user_id": False, "team_id": team.id})
            self.there_and_back("leads", lead, "give", lena.id)
            self.there_and_back("leads", lead, "take")
        step = lead.activity_schedule("mail.mail_activity_data_call", date(2026, 6, 8), "Call back", user_id=lena.id)
        self.there_and_back("follow_ups", step, "tomorrow", None, lambda: lead)

    def test_tasks(self):
        self.needs("project.task")
        lena = self.users["lena"]
        lena.group_ids += self.env.ref("project.group_project_user")
        project = self.env["project.project"].create({"name": "Spring opening", "allow_task_dependencies": True})
        first = self.env["project.task"].create({"name": "Before the others", "project_id": project.id})
        for state in ("01_in_progress", "02_changes_requested", "03_approved", "04_waiting_normal"):
            task = self.env["project.task"].create({
                "name": state, "project_id": project.id, "user_ids": [(6, 0, lena.ids)], "date_deadline": datetime(2026, 6, 8, 20)})
            task.write({"depend_on_ids": [(6, 0, first.ids)]} if state == "04_waiting_normal" else {"state": state})
            self.assertEqual(task.state, state)
            self.there_and_back("late_tasks", task, "tomorrow")
            self.there_and_back("late_tasks", task, "done")
            task.user_ids = False
            self.there_and_back("late_tasks", task, "give", lena.id)
            task.date_deadline = False
            self.there_and_back("free_tasks", task, "give", self.users["owen"].id)
            self.there_and_back("free_tasks", task, "take")

    def test_a_task_that_had_to_wait(self):
        """Done all the same, and then the task that it waited for is done as well. With Undo it doesn't wait for anything any more."""
        self.needs("project.task")
        project = self.env["project.project"].create({"name": "Spring opening", "allow_task_dependencies": True})
        first = self.env["project.task"].create({"name": "Order the pots", "project_id": project.id})
        task = self.env["project.task"].create({"name": "Fill the pots", "project_id": project.id, "user_ids": [(6, 0, self.users["dana"].ids)],
                                                "date_deadline": datetime(2026, 6, 8, 20)})
        task.depend_on_ids = first
        self.assertEqual(task.state, "04_waiting_normal")
        answer = self.press("dana", "late_tasks", task, "done")
        first.state = "1_done"
        self.undo("dana", "late_tasks", task, "done", answer)
        self.assertEqual(task.state, "01_in_progress")

    def test_repairs(self):
        """With Easy Repairs, "It works again" also moves it to another column, and writes down who did it."""
        self.needs("maintenance.request")
        for state in ("normal", "changes_requested", "approved"):
            for stage in self.env["maintenance.stage"].search([], limit=3):
                repair = self.env["maintenance.request"].create({"name": f"{state}, {stage.name}", "user_ids": False})
                repair.write({"user_ids": False, "state": state, "stage_id": stage.id})
                self.there_and_back("repairs", repair, "works")
                self.there_and_back("repairs", repair, "give", self.users["owen"].id)

    def order(self, *days):
        shop = self.env["res.partner"].create({"name": "Maple Street Pottery"})
        pots = self.env["product.product"].create({"name": "Clay pots", "type": "consu", "supplier_taxes_id": False})
        return self.env["purchase.order"].create({"partner_id": shop.id, "user_id": self.users["dana"].id, "order_line": [
            (0, 0, {"product_id": pots.id, "product_qty": 5, "price_unit": 3, "date_planned": day}) for day in days]})

    def test_orders(self):
        self.needs("purchase.order")
        for state in ("draft", "sent", "to approve"):
            order = self.order(datetime(2026, 6, 14, 16))
            order.state = state
            self.there_and_back("orders", order, "drop", None, lambda order=order: order.order_line)
            self.assertEqual(order.state, state)

    def test_deliveries(self):
        self.needs("purchase.order")
        for second in (datetime(2026, 6, 20, 16), datetime(2026, 6, 9, 16)):
            order = self.order(datetime(2026, 6, 8, 16), second)
            order.button_confirm()
            order.order_line[0].qty_received = 2 if order.show_receive_button else 0

            def with_it(order=order):
                pickings = order.picking_ids if "picking_ids" in order._fields else ()  # with Odoo's Inventory
                return [*order.order_line, *pickings, *(pickings and pickings.move_ids)]
            self.there_and_back("deliveries", order, "tomorrow", None, with_it)
            if order.show_receive_button:
                self.there_and_back("deliveries", order, "came", None, with_it)

    def test_every_button_with_an_undo_is_tried_here(self):
        """Whoever adds an Undo to the page adds it here as well."""
        tried = {"time_off.approve", "clocks.out", "shifts.put", "expenses.approve", "leads.give", "leads.take", "follow_ups.tomorrow", "late_tasks.tomorrow",
                 "late_tasks.done", "late_tasks.give", "free_tasks.give", "free_tasks.take", "repairs.works", "repairs.give", "orders.drop",
                 "deliveries.tomorrow", "deliveries.came"}
        parts = [part for part in self.env["manager.page"]._parts() if part._original_module == "manager_page"]
        there = {f"{part._name.split('.')[-1]}.{name[6:]}" for part in parts for name in dir(type(part)) if name.startswith("_undo_")
                 and hasattr(type(part), f"_do_{name[6:]}")}
        self.assertEqual(there - {"deliveries.drop", "late_tasks.take", "no_phone.fill"}, tried)
