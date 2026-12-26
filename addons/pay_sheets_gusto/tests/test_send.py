import os
from datetime import timedelta
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from ..models.tool import GustoError, Tool
from ..practice import standin
from .common import PracticeCase


@tagged("post_install", "-at_install")
class TestSend(PracticeCase):
    def row(self, window, name):
        return next((row for row in window.rows if row["name"] == name), None)

    def test_look_before_anything_goes(self):
        sheet = self.a_week()
        before = (self.practice.version, str(self.practice.hours_of(self.first)))
        window = self.window(sheet)
        self.assertEqual((self.practice.version, str(self.practice.hours_of(self.first))), before, "Looking changes nothing there")
        self.assertEqual([row["name"] for row in window._going()], ["Lena Marsh", "Owen Pryce"])
        self.assertEqual(self.row(window, "Owen Pryce")["hours"], [40, 5.5, 0])
        self.assertEqual(self.row(window, "Lena Marsh")["hours"], [7.33, 0, 0], "In decimals")
        for name, why in (("Dana Whitlock", "salary"), ("Priya Nand", "more than one job"), ("Theo Banks", "Not matched"),
                          ("Marcus Bell", "not on this pay sheet")):
            self.assertIn(why, self.row(window, name)["why"])
        self.assertEqual([name for name, _what in window._todo()], ["Priya Nand", "Theo Banks", "Marcus Bell"], "A salary needs no hours")
        self.assertEqual((window.going, window.unmatched), (2, 1))
        self.assertIn("Practice mode", window.table)
        self.assertIn("nothing yet", window.table)

    def test_sending(self):
        sheet = self.a_week()
        self.window(sheet.with_user(self.manager)).with_user(self.manager).action_send()
        self.assertEqual((self.there("Owen Pryce"), self.there("Lena Marsh")), ([40, 5.5, 0], [7.33, 0, 0]))
        alone = [self.there(name) for name in ("Priya Nand", "Theodore Banks", "Marcus Bell")]
        self.assertEqual(alone, [[0, 0, 0], [0, 0, 0], [12, 0, 0]], "Left as they were")
        self.assertEqual((sheet.gusto_sent_by_id, sheet.gusto_changed, sheet.gusto_where), (self.manager, False, self.address))
        self.assertIn("the practice payroll", sheet.gusto_card)
        self.assertEqual([one[0] for one in sheet.gusto_todo], ["Priya Nand", "Theo Banks", "Marcus Bell"])
        self.assertIn("in the draft already", self.window(sheet).table)

    def test_time_off_is_for_by_hand(self):
        kind = self.env["hr.work.entry.type"].sudo().search([("requires_allocation", "=", False), ("count_as", "=", "absence")], limit=1)
        day = self.first + timedelta(days=1)
        leave = self.env["hr.leave"].sudo().create({
            "employee_id": self.owen.id, "work_entry_type_id": kind.id, "request_date_from": day, "request_date_to": day})
        leave.state = "validate"
        self.work(self.owen, 2, 8)
        self.connect()
        window = self.window(self.approved())
        self.assertEqual((len(window._going()), window._todo()[0]), (1, ["Owen Pryce", f"8 h {kind.name}"]))

    def test_overtime_on_a_salary(self):
        """Nothing goes for her, but somebody should know: some salaries come with overtime."""
        for day in range(5):
            self.work(self.dana, day, 9)
        self.work(self.owen, 1, 8)
        self.connect()
        window = self.window(self.approved())
        self.assertIn(["Dana Whitlock", "5 h overtime. On a salary there. Check if overtime is paid on top"], window._todo())
        self.assertEqual([row["name"] for row in window._going()], ["Owen Pryce"])

    def test_a_correction_replaces_what_is_there(self):
        sheet = self.a_week()
        self.window(sheet).action_send()
        sheet.action_reopen()
        self.assertTrue(sheet.gusto_changed)
        self.assertIn("Approve them, then send them once more", sheet.gusto_card)
        self.env["hr.attendance"].search([("employee_id", "=", self.owen.id)], order="check_in desc", limit=1).unlink()
        sheet.action_refresh()
        sheet.action_approve()
        self.assertIn("Send them once more", sheet.gusto_card)
        self.window(sheet).action_send()
        self.assertEqual((self.there("Owen Pryce"), sheet.gusto_changed), ([37.5, 0, 0], False), "The overtime there is gone as well")

    def test_a_correction_down_to_nothing(self):
        """Lena's hours were a mistake, and all that is left of them is one accidental tap. Priya's are for by hand, and so is taking them out."""
        sheet = self.a_week()
        self.window(sheet).action_send()
        priya = next(one for one in self.practice.people if one["first_name"] == "Priya")
        self.practice.hours_of(self.first)[priya["uuid"], priya["jobs"][0]["uuid"]]["Regular Hours"] = 8.0
        sheet.action_reopen()
        for who in (self.lena, self.priya):
            row = self.env["hr.attendance"].search([("employee_id", "=", who.id)])
            row.check_out = row.check_in + timedelta(seconds=10)
        sheet.action_refresh()
        sheet.action_approve()
        window = self.window(sheet)
        self.assertEqual((self.row(window, "Lena Marsh")["hours"], self.row(window, "Lena Marsh")["there"]), ([0, 0, 0], [7.33, 0, 0]))
        self.assertIn(["Priya Nand", "Has 8 h there, but none on this pay sheet"], window._todo())
        window.action_send()
        self.assertEqual((self.there("Lena Marsh"), self.there("Owen Pryce")), ([0, 0, 0], [40, 5.5, 0]))
        self.assertIsNone(self.row(self.window(sheet), "Lena Marsh"), "Nothing here and nothing there: nothing to say")

    def test_a_change_for_somebody_else(self):
        """Not only for those whose hours went. Priya's are entered by hand there, and Alex was not on the sheet at all."""
        sheet = self.a_week()
        self.window(sheet).action_send()
        alex = self.env["hr.employee"].sudo().create({
            "name": "Alex Juniper", "company_id": self.company.id, "date_version": self.first, "contract_date_start": self.first})
        for who, by_hand in ((self.priya, "13 h."), (alex, "5 h.")):
            old = self.window(sheet)
            sheet.action_reopen()
            self.work(who, 4, 5)
            sheet.action_approve()  # the first time it only shows the new numbers
            sheet.action_approve()
            self.assertEqual((sheet.state, sheet.gusto_changed), ("approved", True), who.name)
            with self.assertRaisesRegex(UserError, "Something changed"):
                old.action_send()
            self.window(sheet).action_send()
            self.assertFalse(sheet.gusto_changed)
            self.assertIn(by_hand, dict(sheet.gusto_todo)[who.name])

    def test_somebody_left_in_the_middle(self):
        """Their last hours are on this payroll there, so they go. It doesn't matter if we ever saw them before they left, there or here."""
        self.practice.left = {standin.KEY(name): self.first + timedelta(days=3) for name in ("Owen Pryce", "Lena Marsh")}
        self.owen.sudo().active = False
        sheet = self.a_week()
        self.assertFalse(self.env["gusto.person"].search([("left", "=", True)]), "Nobody was asked about them yet")
        window = self.window(sheet)
        self.assertEqual([row["name"] for row in window._going()], ["Lena Marsh", "Owen Pryce"])
        self.assertIn("Check that a last payroll has not paid these hours already", window.table)
        window.action_send()
        self.assertEqual((self.there("Owen Pryce"), self.there("Lena Marsh")), ([40, 5.5, 0], [7.33, 0, 0]))
        self.practice.left[standin.KEY("Owen Pryce")] = self.first - timedelta(days=3)
        self.assertIn(["Owen Pryce", "40 h, 5.5 h overtime. Left there, and is not on this payroll"], self.window(sheet)._todo())

    # ------------------------------------------------------------ when it must not go
    def test_only_approved_hours(self):
        sheet = self.a_week()
        window = self.window(sheet)
        self.work(self.lena, 3, 2)
        with self.assertRaisesRegex(UserError, "Hours changed"):
            sheet.action_gusto()
        sheet.action_reopen()
        with self.assertRaisesRegex(UserError, "Approve the hours first"):
            window.action_send()
        sheet.action_approve()
        with self.assertRaisesRegex(UserError, "Something changed"):
            window.action_send()
        self.assertEqual((self.there("Lena Marsh"), sheet.gusto_sent_on), ([0, 0, 0], False))

    def test_somebody_changed_it_there(self):
        sheet = self.a_week()
        window = self.window(sheet)
        self.practice.version += 1
        with self.assertRaisesRegex(UserError, "changed this payroll in Gusto in the meantime"):
            window.action_send()
        self.assertEqual((self.there("Owen Pryce"), sheet.gusto_sent_on), ([0, 0, 0], False))

    def test_already_run(self):
        sheet = self.a_week()
        window = self.window(sheet)
        self.practice.run.add(self.first)
        with self.assertRaisesRegex(UserError, "processed"):
            window.action_send()
        with self.assertRaisesRegex(UserError, "already run"):
            sheet.action_gusto()

    def test_other_days_there(self):
        self.connect()
        self.work(self.owen, 8, 8)
        sheet = self.approved(self.first + timedelta(days=7))
        with self.assertRaisesRegex(UserError, "no payroll for exactly these days"):
            sheet.action_gusto()

    def test_hours_that_do_not_arrive(self):
        sheet = self.a_week()
        window = self.window(sheet)
        self.practice.lose = True
        window.action_send()
        self.assertTrue(sheet.gusto_sent_on)
        self.assertIn("Please check: Gusto shows nothing, and we sent 40 h, 5.5 h overtime", [what for _name, what in sheet.gusto_todo])

    def test_no_answer(self):
        """If it goes silent while we send, the hours may be there. So nobody gets to read that nothing was sent."""
        sheet = self.a_week()
        window = self.window(sheet)
        self.practice.hang_up = True
        with self.assertRaisesRegex(UserError, "may be there or not"):
            window.action_send()
        self.assertEqual((self.there("Owen Pryce"), sheet.gusto_sent_on), ([40, 5.5, 0], False))
        self.practice.hang_up = False
        again = self.window(sheet)
        self.assertIn("in the draft already", again.table)
        again.action_send()
        self.assertTrue(sheet.gusto_sent_on)
        with patch.object(Tool, "run", side_effect=GustoError("Technical words", "silent")), self.assertRaisesRegex(UserError, "Nothing was sent, because"):
            sheet.action_gusto()

    def test_several_places(self):
        """Hours cannot say where they were worked. So whoever works at two places is for a person to enter."""
        self.practice.several_places = [one["uuid"] for one in self.practice.people if one["first_name"] == "Owen"]
        sheet = self.a_week()
        self.assertFalse(self.row(self.window(sheet), "Owen Pryce")["why"], "The company has one place, so nobody is asked")
        self.practice.places = 2
        window = self.window(sheet)
        self.assertIn("more than one place", self.row(window, "Owen Pryce")["why"])
        self.assertEqual([row["name"] for row in window._going()], ["Lena Marsh"])

    def test_somebody_came_from_another_company(self):
        """Owen worked for another company here before, and is still matched in its account. Ours is not asked about the number he has there."""
        other = self.env["res.company"].sudo().create({"name": "Another Nursery"})
        self.owen.sudo().company_id = other
        self.env["gusto.person"].sudo().create({
            "name": "Owen Pryce", "uuid": standin.KEY("Owen Pryce, there"), "company_id": other.id, "employee_id": self.owen.id, "hourly": True})
        self.owen.sudo().company_id = self.company
        self.practice.places = 2
        self.assertEqual(self.row(self.window(self.a_week()), "Owen Pryce")["hours"], [40, 5.5, 0])

    # ------------------------------------------------------------ who may do what
    def test_rights(self):
        sheet = self.a_week()
        window = self.window(sheet.with_user(self.manager)).with_user(self.manager)
        with self.assertRaises(AccessError):
            window.write({"rows": []})
        forged, later = {"gusto_sent_on": "2026-01-01 00:00:00"}, {"first": self.first + timedelta(days=14), "last": self.first + timedelta(days=27)}
        mine = sheet.with_user(self.manager)
        for forge in (lambda: mine.write(forged), lambda: mine.create({**later, **forged}), lambda: mine.copy({**later, **forged}),
                      lambda: mine.with_context(default_gusto_sent_on="2026-01-01 00:00:00").create(later)):
            with self.assertRaises(AccessError):
                forge()
        with self.assertRaises(AccessError):
            sheet.with_user(self.colleague).action_gusto()
        with self.assertRaises(AccessError):
            self.env["gusto.connection"].with_user(self.manager).action_open()

    def test_each_company_for_itself(self):
        """The pay manager of another company sees nothing of ours, and cannot say that somebody in Gusto is one of our people."""
        other = self.env["res.company"].sudo().create({"name": "Another Nursery"})
        mine = {"company_id": other.id, "company_ids": [(6, 0, other.ids)]}
        manager = new_test_user(self.env(su=True), "pay.elsewhere", groups="base.group_user,base.group_system,pay_sheets.group_pay_manager", **mine)
        window = self.window(self.a_week())
        connection = self.env["gusto.connection"].create({})
        person = self.env["gusto.person"].sudo().create({"name": "Marcus Bell", "uuid": "his", "company_id": other.id})
        theirs = lambda record: record.with_user(manager).with_context(allowed_company_ids=other.ids)
        for record in (window, connection, self.env["gusto.person"].search([], limit=1)):
            self.assertTrue(record.with_env(self.env).read(["display_name"]))
            self.assertNotIn(record, theirs(record).search([]))
            with self.assertRaises(AccessError):
                theirs(record).read(["display_name"])
        with self.assertRaises(UserError):
            theirs(person).employee_id = self.theo.id
        with self.assertRaises(AccessError):
            theirs(connection).create({"company_id": self.company.id})
        self.owen.sudo().company_id = other  # he works there now, and is on the payroll there from now on
        person.sudo()._match({"owen pryce"}, set())
        self.assertEqual((person.employee_id, self.env["gusto.person"].search([("name", "=", "Owen Pryce")]).employee_id), (self.owen, self.owen))

    def test_practice_is_not_gusto(self):
        """A sign-in for the practice payroll does not count for Gusto, and hours that went there did not go to Gusto."""
        sheet = self.a_week()
        self.assertTrue(self.company._gusto_connected())
        with patch.dict(os.environ):
            del os.environ["GUSTO_API_BASE_URL"]
            self.assertFalse(self.company._gusto_connected())
            with self.assertRaisesRegex(UserError, "not connected"):
                sheet.with_user(self.manager).action_gusto()
