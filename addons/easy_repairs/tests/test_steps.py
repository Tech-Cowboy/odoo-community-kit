"""The board: what whoever repairs sees, and the buttons."""
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestSteps(Nursery):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.new, cls.taken, cls.repaired, cls.scrap = (cls.env.ref(f"maintenance.{name}") for name in ("stage_0", "stage_1", "stage_3", "stage_4"))

    def board(self, who):
        return {card["id"]: card for card in self.env["maintenance.request"].with_user(who).easy_board()["cards"]}

    def test_take_give_back_done(self):
        request = self.report()
        mine = request.with_user(self.owen)
        mine.easy_take()
        self.assertEqual((request.user_ids, request.stage_id), (self.owen, self.taken))
        mine.easy_give_back()
        self.assertEqual((len(request.user_ids), request.stage_id), (0, self.new))
        mine.easy_done()
        self.assertEqual((request.state, request.stage_id, request.user_ids), ("done", self.repaired, self.owen), "the history says who it was")
        self.assertTrue(request.close_date)
        with self.assertRaises(UserError):
            mine.easy_done()
        mine.easy_open_again()
        self.assertEqual((request.state, request.stage_id), ("normal", self.taken))

    def test_the_day_it_was_closed(self):
        """Odoo remembers it only for what was done. Whoever reported it wants to know it for the other end too."""
        request = self.report().with_user(self.owen)
        for close in (request.easy_done, request.easy_not_needed):
            close()
            today = fields.Date.to_string(fields.Date.context_today(request))
            self.assertEqual((request._for_reporter()["closed"], self.board(self.owen)[request.id]["closed"]), (today, today))
            request.easy_open_again()
            self.assertFalse(request._for_reporter()["closed"])

    def test_only_one_takes_it(self):
        self.team.member_ids = [Command.link(self.theo.id)]
        request = self.report()
        request.with_user(self.owen).easy_take()
        with self.assertRaises(UserError):
            request.with_user(self.theo).easy_take()

    def test_a_team_sees_only_its_own(self):
        """Being in the team is enough, without any other right. Being in another team is not."""
        other = self.env["maintenance.team"].create({"name": "Vehicles", "member_ids": [Command.set(self.theo.ids)]})
        request = self.report()
        self.assertIn(request.id, self.board(self.owen))
        self.assertIn(request.id, self.board(self.dana))
        self.assertNotIn(request.id, self.board(self.theo))
        self.assertNotIn(request.id, self.board(self.lena), "her own report is on her page, not on a board")
        with self.assertRaises(AccessError):
            request.with_user(self.theo).easy_done()
        request.maintenance_team_id = other
        self.assertNotIn(request.id, self.board(self.owen))
        request.with_user(self.theo).easy_done()

    def test_somebody_from_outside_the_team(self):
        request = self.report()
        request.with_user(self.dana).user_ids = self.theo
        self.assertTrue(self.board(self.theo)[request.id]["mine"])
        request.with_user(self.theo).easy_done()

    def test_members_can_not_delete(self):
        with self.assertRaises(AccessError):
            self.report().with_user(self.owen).unlink()

    def test_column_and_state_say_the_same(self):
        request = self.report().with_user(self.owen)
        for stage, state in [(self.repaired, "done"), (self.taken, "normal"), (self.scrap, "cancelled"), (self.new, "normal")]:
            request.stage_id = stage
            self.assertEqual(request.state, state, stage.name)
        request.state = "done"
        self.assertEqual(request.stage_id, self.repaired)
        request.state = "normal"
        self.assertEqual(request.stage_id, self.new)

    def test_a_company_without_odoos_columns(self):
        self.env["maintenance.stage"].create({"name": "Anywhere", "sequence": 0})
        request = self.report()
        (self.repaired | self.taken).unlink()
        request.with_user(self.owen).easy_take()
        request.with_user(self.owen).easy_done()
        self.assertEqual(request.state, "done")

    def test_planned_only_when_somebody_planned_it(self):
        """Odoo's form writes the present moment into the planned date. Tomorrow that would look late."""
        request = self.env["maintenance.request"].with_user(self.dana).create({"name": "From Odoo's form", "maintenance_team_id": self.team.id})
        self.assertTrue(request.schedule_date)
        self.assertFalse(self.board(self.owen)[request.id]["planned"])
        day = fields.Datetime.now() + timedelta(days=2)
        request.with_user(self.owen).easy_plan(day)
        self.assertEqual(self.board(self.owen)[request.id]["planned"], fields.Datetime.to_string(day))
        request.with_user(self.owen).easy_plan(False)
        self.assertFalse(request.schedule_date or request.schedule_end)

    def test_broken_right_now(self):
        find = self.env["maintenance.equipment"].with_user(self.theo).search
        request = self.report()
        pump = self.pump.with_user(self.theo)
        self.assertEqual((pump.is_broken, pump.broken), (True, "Water drips"), "everybody may know that")
        self.assertIn(pump, find([("is_broken", "=", True)]))
        request.with_user(self.owen).easy_done()
        self.assertFalse(pump.is_broken or pump.broken)
        self.assertIn(pump, find([("is_broken", "=", False)]))
        self.assertNotIn(pump, find([("is_broken", "=", True)]))
