import logging
from datetime import timedelta
from time import perf_counter

from odoo import fields
from odoo.tests import tagged

from .common import ManagerCase, NoPhone

_logger = logging.getLogger(__name__)


@tagged("post_install", "-at_install")
class TestMany(ManagerCase):
    def measure(self):
        """How many questions the page asks the database, and how long all of it takes, with nothing in memory."""
        page = self.by("dana")
        page.show()  # rights, views and translations are remembered from the first time on, for everybody
        page = self.by("dana")
        before, start = self.env.cr.sql_log_count, perf_counter()
        areas = page.show()["areas"]
        return self.env.cr.sql_log_count - before, perf_counter() - start, sum(part["count"] for area in areas for part in area["parts"])

    def fill(self, count):
        """The same number of everything that is installed here."""
        moment, numbers = fields.Datetime.now() - timedelta(days=3), range(count)
        self.env["res.partner"].create([{"name": f"Contact {number}", "ref": "waits"} for number in numbers])
        if "project.task" in self.env:
            project = self.env["project.project"].create({"name": "Large", "privacy_visibility": "employees"})
            self.env["project.task"].create([{
                "name": f"Task {number}", "project_id": project.id, "user_ids": [(6, 0, self.users["dana"].ids if number % 2 else [])],
                "date_deadline": moment if number % 3 else False} for number in numbers])
        if "crm.lead" in self.env:
            leads = self.env["crm.lead"].create([{"name": f"Lead {number}", "user_id": self.users["dana"].id if number % 2 else False} for number in numbers])
            for lead in leads[: count // 2]:
                lead.activity_schedule("mail.mail_activity_data_todo", date_deadline=moment.date(), summary="Call", user_id=self.users["dana"].id)
        if "maintenance.request" in self.env:
            self.env["maintenance.request"].create([{"name": f"Broken {number}", "user_ids": False} for number in numbers]).user_ids = False
        if "purchase.order" in self.env:
            shops = self.env["res.partner"].create([{"name": f"Shop {number}"} for number in range(5)])
            product = self.env["product.product"].create({"name": "Pots", "type": "consu"})
            line = (0, 0, {"product_id": product.id, "product_qty": 3, "price_unit": 2, "date_planned": moment})
            orders = self.env["purchase.order"].create([
                {"partner_id": shops[number % 5].id, "order_line": [line]} for number in range(count // 4)])
            orders[: count // 8].button_confirm()

    def test_no_more_questions_with_300_of_everything(self):
        self.add_part(NoPhone)
        self.addCleanup(self.remove_part, NoPhone._name)
        self.fill(8)
        few, _time, _count = self.measure()
        self.fill(300)
        many, seconds, count = self.measure()
        _logger.info("The manager page with %s things waiting: %s queries, %.0f ms", count, many, seconds * 1000)
        self.assertGreaterEqual(count, 300)
        self.assertLessEqual(many, few + 6, "It reads the rows it shows, however many there are")
        self.assertLess(seconds, 3)
