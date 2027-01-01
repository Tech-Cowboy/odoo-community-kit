from unittest.mock import patch

from odoo.tests import tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestMany(Nursery):
    def fill(self, count):
        for number in range(count):
            contact = self.there.contact(f"Customer {number}", f"customer{number}@calder.example")
            came = f"2026-01-01T00:{number // 60:02}:{number % 60:02}.000Z"
            self.there.opportunity(contact, self.yard, number % 3, f"Garden {number}", number, createdAt=came)

    def test_more_than_one_page(self):
        self.fill(620)
        self.start()
        leads = self.leads.search([("highlevel_id", "!=", False)])
        self.assertEqual(len(leads), 620)
        self.assertEqual(leads.search_count([("name", "=", "Garden 619"), ("expected_revenue", "=", 619)]), 1)
        self.assertEqual(self.account.last_calls, 10, "3 lists, 2 pages of leads, 4 of notes, 1 of follow-ups")
        self.look()
        self.assertEqual(self.account.last_calls, 10)
        self.assertFalse(self.asked())
        self.assertIn("620 leads came", self.trips.mapped("words"))
        self.assertEqual(len(self.trips), 1, "One line in the diary, and not 620")

    def test_a_round_that_takes_too_long(self):
        """It stops after a while, goes on in the next round, and nothing comes twice."""
        self.fill(120)
        self.accounts.connect("made-up-key")
        self.accounts.start([self.yard["id"]])
        with patch("odoo.addons.crm_highlevel.models.account.WORK", -1):
            self.round()
            self.assertEqual(self.leads.search_count([("highlevel_id", "!=", False)]), 50)
            self.assertEqual(self.accounts.page()["progress"], [50, 120])
            self.assertFalse(self.account.trouble)
        self.round()
        self.assertEqual(self.leads.search_count([("highlevel_id", "!=", False)]), 120)
        self.assertFalse(self.accounts.page()["progress"])
        self.assertEqual(len(set(self.leads.search([("highlevel_id", "!=", False)]).mapped("name"))), 120)

    def test_one_bad_day_stops_nothing_for_good(self):
        """Whatever goes wrong inside, the scheduled job itself never fails. Odoo would switch it off."""
        self.fill(1)
        self.start()
        with patch.object(self.registry["highlevel.account"], "_notes_in", side_effect=KeyError("dateAdded")), \
                self.assertLogs("odoo.addons.crm_highlevel.models.account", "ERROR"):
            self.look()
        self.assertEqual(self.account.trouble_kind, "odoo")
        self.account.wait_until = False
        self.look()
        self.assertFalse(self.account.trouble)
