"""The clock on the wall. The company is on UTC here, as in every new Odoo, and the people are in Chicago."""
from datetime import date, datetime

from freezegun import freeze_time

from odoo.tests import tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestClock(Nursery):
    def coming(self):
        return self.row(self.soil)["coming"][0]

    def test_late_in_the_evening(self):
        with freeze_time(datetime(2027, 1, 15, 4, 30)):  # in Chicago it is still the 14th, half past ten in the evening
            self.assertEqual(self.page.with_user(self.dana)._today(), date(2027, 1, 14))
            self.order()
            self.assertEqual(self.coming()["day"], "2027-01-17", "three days from the 14th")
        for moment, late in ((datetime(2027, 1, 18, 5, 59), False), (datetime(2027, 1, 18, 6, 1), True)):  # a minute before midnight, and one after
            with freeze_time(moment):
                self.assertEqual(self.coming()["late"], late)

    def test_when_the_clocks_change(self):
        """The nights in March and November when an hour is missing or comes twice."""
        for day, noon in (("2027-03-14", 17), ("2027-11-07", 18)):
            order = self.order(day=day)
            self.assertEqual((order.date_planned.hour, self.coming()["day"]), (noon, day))
            self.page.with_user(self.dana).supplies_not_coming(order.id)

    def test_the_company_has_a_zone(self):
        """Then this one counts for everybody, also for somebody who looks from far away."""
        if "tz" not in self.env.company._fields:
            self.skipTest("In this build a company has no time zone of its own")
        self.env.company.tz = "America/New_York"
        self.dana.tz = "Asia/Tokyo"
        with freeze_time(datetime(2027, 1, 15, 4, 30)):
            self.assertEqual(self.page.with_user(self.dana)._today(), date(2027, 1, 14))
