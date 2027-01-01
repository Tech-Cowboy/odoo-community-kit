"""The message in the morning: once a day, once for each supply, and by the clock on the wall."""
from datetime import datetime
from unittest.mock import patch

from freezegun import freeze_time

from odoo.tests import tagged

from .common import Nursery

CHICAGO_AT_SEVEN = datetime(2030, 1, 15, 13, 5)  # 13:05 in UTC


@tagged("post_install", "-at_install")
class TestMorning(Nursery):
    def setUp(self):
        super().setUp()
        self.env["product.product"].search([("is_supply", "=", True), ("id", "not in", (self.soil | self.gloves).ids)]).product_tmpl_id.is_supply = False
        self.gloves.supply_days = self.soil.supply_days = 5

    def morning(self, when=CHICAGO_AT_SEVEN):
        with freeze_time(when):
            self.page._cron_morning()

    def test_once(self):
        with freeze_time(datetime(2030, 1, 5, 15)):
            self.count(self.soil, 3)
            self.count(self.gloves, 9)
        self.morning(datetime(2030, 1, 15, 12, 30))
        self.assertFalse(self.heard(self.dana), "half past six in Chicago")
        self.morning()
        self.assertEqual(self.heard(self.dana), ["Runs low: Potting soil"])
        self.morning(datetime(2030, 1, 15, 14, 5))
        self.morning(datetime(2030, 1, 16, 13, 5))
        self.assertEqual(self.heard(self.dana), ["Runs low: Potting soil"], "she knows")

    def test_again_after_there_was_enough(self):
        with freeze_time(datetime(2030, 1, 14, 15)):
            self.count(self.soil, 1)
            self.count(self.gloves, 90)
        self.morning()
        with freeze_time(datetime(2030, 1, 15, 15)):
            self.count(self.soil, 30, who=self.theo)
        self.morning(datetime(2030, 1, 16, 13, 5))
        self.assertFalse(self.soil.supply_told_on)
        with freeze_time(datetime(2030, 1, 16, 15)):
            self.count(self.soil, 1, who=self.theo)
        self.morning(datetime(2030, 1, 17, 13, 5))
        self.assertEqual(len(self.heard(self.dana)), 2)

    def test_somebody_said_so(self):
        with freeze_time(datetime(2030, 1, 14, 15)):
            self.count(self.gloves, 90)
            self.page.with_user(self.owen).supplies_report(self.soil.id, left=1)
        self.morning()
        self.assertEqual(self.heard(self.dana), ["Runs low: Potting soil"], "that was the message")

    def test_an_order_that_is_late(self):
        """While it is on its way, nobody has to hear about it. When it should have been here yesterday, and none are left, Dana hears it once."""
        with freeze_time(datetime(2030, 1, 14, 15)):
            self.count(self.gloves, 90)
            self.page.with_user(self.owen).supplies_report(self.soil.id, left=0)
            self.order(quantity=6, day="2030-01-16")
        for day in (15, 16):
            self.morning(datetime(2030, 1, day, 13, 5))
        self.assertEqual(self.heard(self.dana), ["Runs low: Potting soil"], "that was Owen, before she ordered it")
        for day in (17, 18, 19):
            self.morning(datetime(2030, 1, day, 13, 5))
        self.assertEqual(self.heard(self.dana), ["Runs low: Potting soil"] * 2)
        message = self.env["mail.message"].search([("subject", "=", "Runs low: Potting soil")], order="id desc", limit=1)
        self.assertIn("none left, ordered at Garden Supply and should have been here on Wednesday, January 16", message.body)

    def test_switched_off(self):
        self.env["ir.config_parameter"].set_bool("easy_supplies.morning", False)
        with freeze_time(datetime(2030, 1, 14, 15)):
            self.count(self.soil, 1)
        self.morning()
        self.assertFalse(self.heard(self.dana))

    def test_a_problem_is_logged(self):
        """One company with a problem must not switch the job off for all."""
        broken = patch.object(self.env.registry["easy.supplies"], "_morning", side_effect=ValueError("broken"))
        with broken, self.assertLogs("odoo.addons.easy_supplies.models.notice", "ERROR") as log:
            self.morning()
        self.assertIn("did not go out", log.output[0])
