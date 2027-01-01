"""Every single button and every Undo, tried by everybody: by Dana, who may do everything, by Owen, who may do half of it, by Kim, who has the
page and no right in any app, and by Lena, who is no manager."""
import logging
from contextlib import closing
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import PAGE, ManagerCase, NoPhone

_logger = logging.getLogger(__name__)
OWENS = ("no_phone", "late_tasks", "free_tasks", "repairs")
NOT_OFFERED = {("no_phone", "_do_secret"), ("deliveries", "_do_confirm"), ("deliveries", "_do_drop"), ("deliveries", "_undo_drop")}


@tagged("post_install", "-at_install")
class TestRights(ManagerCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.add_part(NoPhone)
        cls.addClassCleanup(cls.remove_part, NoPhone._name)
        cls.join("kim", PAGE)

    def one_of_everything(self):
        """Something that waits for each part whose app is installed here. A late task that nobody has gets another button, so there are two."""
        now, dana, lena = fields.Datetime.now(), self.users["dana"], self.users["lena"]
        long_ago, soon = now - timedelta(days=2), now + timedelta(days=2)
        yield "no_phone", self.env["res.partner"].create({"name": "Rosa Field", "ref": "waits"})
        if "hr.employee" in self.env:
            person = self.employee("lena")
        if "hr.leave" in self.env:
            lena.group_ids += self.env.ref("hr_holidays.group_hr_holidays_employee")
            kind = self.env["hr.work.entry.type"].create({
                "name": "Vacation", "code": "TESTVAC", "count_as": "absence", "requires_allocation": False, "leave_validation_type": "hr",
                "request_unit": "day"})
            monday = now.date() + timedelta(days=14 - now.weekday())
            yield "time_off", self.env["hr.leave"].with_user(lena).create({
                "employee_id": person.id, "work_entry_type_id": kind.id, "request_date_from": monday, "request_date_to": monday}).sudo()
        if "hr.attendance" in self.env:
            yield "clocks", self.env["hr.attendance"].create({"employee_id": person.id, "check_in": long_ago})
        if "week.schedule" in self.env:
            yield "shifts", self.shifts.create({"name": "Register", "start": soon, "stop": soon + timedelta(hours=4), "needed": 1})
        if "staff.cost" in self.env:
            cost = self.env["staff.cost"].with_user(lena).create({"name": "Gloves", "price": 20, "note": "No receipt"})
            cost.action_send()
            yield "expenses", cost.sudo()
        if "staff.paper" in self.env:
            paper = self.env["staff.paper"].with_user(dana).create({"name": "Safety rules", "body": "<p>Wear shoes.</p>"}).sudo()
            paper.action_ask()
            paper.sign_ids.reminded_on = fields.Date.today() - timedelta(days=5)
            yield "papers", paper
        if "crm.lead" in self.env:
            yield "leads", self.env["crm.lead"].create({"name": "Twelve big pots", "user_id": False})
            lead = self.env["crm.lead"].create({"name": "A hedge", "user_id": dana.id})
            yield "follow_ups", lead.activity_schedule("mail.mail_activity_data_todo", date_deadline=long_ago.date(), summary="Call", user_id=dana.id)
        if "maintenance.request" in self.env:
            pump = self.env["maintenance.request"].create({"name": "The pump leaks", "user_ids": False})
            pump.user_ids = False
            yield "repairs", pump
        if "project.task" in self.env:
            project = self.env["project.project"].create({"name": "Spring opening", "privacy_visibility": "employees"})
            for part, due, who in (("late_tasks", long_ago, dana), ("late_tasks", long_ago, dana.browse()), ("free_tasks", False, dana.browse())):
                yield part, self.env["project.task"].create({
                    "name": "Order labels", "project_id": project.id, "date_deadline": due, "user_ids": [(6, 0, who.ids)]})
        if "purchase.order" in self.env:
            shop = self.env["res.partner"].create({"name": "Maple Street Pottery"})
            pots = self.env["product.product"].create({"name": "Pots", "type": "consu"})
            orders = self.env["purchase.order"].create([{"partner_id": shop.id, "order_line": [
                (0, 0, {"product_id": pots.id, "product_qty": 3, "price_unit": 2, "date_planned": due})]} for due in (soon, long_ago)])
            orders[1].button_confirm()
            yield from zip(("orders", "deliveries"), orders)

    def test_every_button_and_every_undo(self):
        self.tried = set()
        for part, thing in self.one_of_everything():
            managers = ("dana", "owen") if part in OWENS else ("dana",)
            others = ["lena"] if part == "no_phone" else {"owen", "kim", "lena"} - set(managers)  # contacts are something that Kim may change too
            for other in {"owen", "kim"} & set(others):
                self.assertNotIn(thing.id, [row["id"] for row in self.part(other, part)["rows"]], f"{other} sees buttons that can't work: {part}")
            for who in managers:
                for button in self.row(who, part, thing)["buttons"]:
                    with self.subTest(part=part, button=button["name"], who=who), closing(self.env.cr.savepoint()):
                        self.try_it(who, others, part, thing, button)
        every = {(name.split(".")[-1], method) for name in set(self.env.registry.descendants(["manager.part"], "_inherit")) - {"manager.part"}
                 for method in dir(self.env[name]) if method.startswith(("_do_", "_undo_"))
                 if self.env[name]._there() and self.env[name]._original_module in ("manager_page", None)}
        counted_there = {("deliveries", "_do_came"), ("deliveries", "_undo_came")} if "stock.picking" in self.env else set()  # with Inventory
        self.assertFalse(every - NOT_OFFERED - counted_there - self.tried, "Nobody has tried these")
        undos = sum(method.startswith("_undo_") for _part, method in self.tried)
        _logger.info("Tried by everybody: %s buttons, %s of them with Undo", len(self.tried) - undos, undos)

    def try_it(self, who, others, part, thing, button):
        """The others first: nothing happens, and it still waits. Then somebody who may, and the same again with Undo."""
        name, row, given = button["name"], self.row(who, part, thing), self.given(who, part, thing, button)
        for other in others:
            self.turned_down(other, "answer", part, thing, name, given)
            self.turned_down(other, "people", part, thing)
        self.assertEqual(self.row(who, part, thing), row, "Nothing has changed")
        answer = self.press(who, part, thing, name, given, seen=row["seen"])
        self.turned_down(who, "answer", part, thing, name, given)  # not a second time
        self.tried.add((part, f"_do_{name}"))
        if "undo" in answer:
            for other in others:
                self.turned_down(other, "undo", part, thing, name, **answer["undo"])
            self.undo(who, part, thing, name, answer)
            self.assertEqual([one["name"] for one in self.row(who, part, thing)["buttons"]], [one["name"] for one in row["buttons"]])
            self.tried.add((part, f"_undo_{name}"))

    def given(self, who, part, thing, button):
        """What they write or choose in the small window."""
        if button.get("ask") == "who":
            people = self.by(who).people(f"manager.part.{part}", thing.id)["people"]
            return next(person["id"] for person in people if not person["off"])
        return {"why": "Because", "when": button.get("value") or button.get("from")}.get(button.get("ask"))

    def turned_down(self, who, method, part, thing, *args, **more):
        """With an error, or with "This isn't there any more" when they can't even see it."""
        try:
            with self.env.cr.savepoint():
                answer = getattr(self.by(who), method)(f"manager.part.{part}", thing.id, *args, **more)
        except UserError:  # not being allowed is one of these as well
            return
        self.assertTrue(answer.get("late"), f"{who} could do it")
