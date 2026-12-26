import base64
import io
from datetime import date

from PIL import Image

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import JsonRpcException, freeze_time, new_test_user, tagged

from odoo.addons.staff_own.tests.common import NO, StaffCase


def photo(color="white"):
    out = io.BytesIO()
    Image.new("RGB", (30, 60), color).save(out, "JPEG")
    return {"filename": "receipt.jpg", "content": base64.b64encode(out.getvalue()).decode()}


@tagged("post_install", "-at_install")
class TestCosts(StaffCase):

    def setUp(self):
        super().setUp()
        self.env.company.cost_rate = 0
        self.cost = self.spend("Owen")

    def spend(self, who, **values):
        return self.by(who, self.env["staff.cost"]).create({"name": "Hose clamps", "price": 42.5, "receipt": photo(), **values})

    def receipt_file(self, cost):
        return self.env["ir.attachment"].search([("res_model", "=", "staff.cost"), ("res_field", "=", "receipt"), ("res_id", "=", cost.id)])

    # ------------------------------------------------------------ from the receipt to the money
    def test_from_the_receipt_to_the_money(self):
        self.assertEqual((self.cost.state, self.cost.amount, self.cost.employee_id), ("draft", 42.5, self.people["Owen"]))
        self.by("Owen", self.cost).action_send()
        self.by("Owen", self.cost).action_take_back()
        self.by("Owen", self.cost).write({"price": 40})
        self.by("Owen", self.cost).action_send()
        self.by("Dana", self.cost).action_approve()
        self.by("Dana", self.cost).action_paid()
        self.assertEqual((self.cost.state, self.cost.amount, self.cost.answered_by_id, self.cost.paid_on), ("paid", 40, self.users["Dana"], fields.Date.context_today(self.by("Dana", self.cost))))
        self.by("Dana", self.cost).action_undo()
        self.assertEqual((self.cost.state, self.cost.paid_on), ("approved", False))

    def test_declined_with_a_reason_and_sent_again(self):
        self.by("Owen", self.cost).action_send()
        with self.assertRaises(NO):
            self.by("Dana", self.cost).action_decline()
        self.by("Dana", self.cost).write({"answer": "Which project was it for?"})
        self.by("Dana", self.cost).action_decline()
        self.assertEqual(self.by("Owen", self.cost).answer, "Which project was it for?")
        self.by("Owen", self.cost).write({"note": "The greenhouse"})
        self.by("Owen", self.cost).action_send()
        self.assertEqual((self.cost.state, self.cost.answer), ("asked", False))

    def test_something_has_to_be_there_to_send(self):
        for values in ({"price": 0}, {"receipt": False}, {"kind": "drove"}, {"kind": "drove", "distance": 0}):
            with self.assertRaises(NO):
                self.by("Owen", self.spend("Owen", **values)).action_send()
        self.by("Owen", self.spend("Owen", receipt=False, note="The machine gave none")).action_send()

    def test_driving_keeps_the_rate_it_was_written_down_with(self):
        drive = self.spend("Owen", kind="drove", distance=38, receipt=False)
        with self.assertRaises(NO):  # nobody has set one yet
            self.by("Owen", drive).action_send()
        self.env.company.cost_rate = 0.5
        self.by("Owen", drive).action_send()
        self.env.company.cost_rate = 0.625
        self.assertEqual((drive.rate, drive.amount), (0.5, 19))
        self.assertEqual(self.spend("Owen", kind="drove", distance=8).amount, 5)

    def test_a_rate_that_comes_later_for_the_other_unit(self):
        """Written down in miles, before anybody set a rate. Then the company chose kilometers, or the other way round."""
        for unit, other, far, rate, amount in (("mile", "km", 100, 0.3, 48.27), ("km", "mile", 100, 0.7, 43.47), ("km", "km", 100, 0.3, 30)):
            self.env.company.write({"cost_rate": 0, "cost_unit": unit})
            drive = self.spend("Owen", kind="drove", distance=far, receipt=False)
            self.env.company.write({"cost_rate": rate, "cost_unit": other})
            self.by("Owen", drive).action_send()
            self.assertEqual((drive.unit, drive.rate, round(drive.amount, 2)), (other, rate, amount))

    def test_only_what_was_on_the_page_is_approved(self):
        self.by("Owen", self.cost).action_send()
        seen = self.by("Dana", self.cost).times_sent
        self.by("Owen", self.cost).action_take_back()
        self.by("Owen", self.cost).write({"price": 1000})
        self.by("Owen", self.cost).action_send()
        for button in ("action_approve", "action_decline"):
            self.by("Dana", self.cost).answer = "Fine"
            for number in (seen, {str(self.cost.id): seen}):  # from the form, and from the list
                with self.assertRaises(NO):
                    getattr(self.by("Dana", self.cost).with_context(seen_times_sent=number), button)()
        with self.assertRaises(JsonRpcException):
            self.rpc("Dana", self.cost, "action_approve", context={"seen_times_sent": seen})
        self.assertEqual(self.cost.state, "asked")
        now = self.by("Dana", self.cost).times_sent
        self.rpc("Dana", self.cost, "action_approve", context={"seen_times_sent": {str(self.cost.id): now}})
        self.assertEqual((self.cost.state, self.cost.amount), ("approved", 1000))
        with self.assertRaises(NO):
            self.by("Owen", self.cost).write({"times_sent": seen})

    # ------------------------------------------------------------ who may do what
    def test_nobody_answers_their_own(self):
        for who, other in (("Dana", "Alex"), ("Alex", "Dana"), ("Owen", "Dana")):
            own = self.spend(who)
            self.by(who, own).action_send()
            with self.assertRaises(NO):
                self.by(who, own).write({"answer": "Fine"})
            for button in ("action_approve", "action_decline", "action_undo"):
                with self.assertRaises(NO):
                    getattr(self.by(who, own), button)()
            self.by(other, own).action_approve()
            for button in ("action_paid", "action_undo"):
                with self.assertRaises(NO):
                    getattr(self.by(who, own), button)()

    def test_giving_the_own_record_away_for_a_moment_does_not_help(self):
        own = self.spend("Dana")
        self.by("Dana", own).action_send()
        self.people["Dana"].user_id = False
        with self.assertRaises(NO):
            self.by("Dana", own).action_approve()

    def test_nothing_is_smuggled_in(self):
        tricks = {"state": "approved", "employee_id": self.people["Lena"].id, "rate": 99, "amount": 5000, "answer": "Fine", "answered_by_id": self.users["Dana"].id, "paid_on": "2026-01-01"}
        cost = self.by("Owen", self.env["staff.cost"]).with_context(**{f"default_{name}": value for name, value in tricks.items()}).create({"name": "x", "price": 1, **tricks})
        self.assertEqual([cost.state, cost.employee_id, cost.rate, cost.amount, cost.answer, cost.answered_by_id.id, cost.paid_on], ["draft", self.people["Owen"], 0, 1, False, False, False])
        for name, value in tricks.items():
            with self.assertRaises(NO):
                self.by("Owen", cost).write({name: value})

    def test_nobody_reads_those_of_somebody_else(self):
        self.assertHidden("Lena", self.cost, "name")
        self.assertHidden("Dana", self.cost, "name")  # not even managers, before it is sent
        self.by("Owen", self.cost).action_send()
        self.assertHidden("Lena", self.cost, "amount")
        for address in (f"/web/content/staff.cost/{self.cost.id}/receipt", f"/web/content/{self.receipt_file(self.cost).id}"):
            self.assertEqual(self.file("Lena", address).status_code, 404)
            self.assertEqual(self.file("Owen", address).status_code, 200)
            self.assertEqual(self.file("Dana", address).status_code, 200)
        shown = self.file("Lena", f"/web/image/staff.cost/{self.cost.id}/receipt")  # Odoo shows its placeholder instead
        self.assertNotEqual(shown.content, self.cost.receipt.content)
        for button in ("action_send", "action_take_back", "action_approve"):
            with self.assertRaises(NO):
                getattr(self.by("Lena", self.cost), button)()
        with self.assertRaises(NO):
            self.by("Lena", self.env["mail.message"].search([("model", "=", "staff.cost"), ("res_id", "=", self.cost.id)])).read(["body"])

    def test_what_is_sent_stays_as_it_is(self):
        self.by("Owen", self.cost).action_send()
        file = self.receipt_file(self.cost)
        self.assertTrue(file)
        for state in ("asked", "approved", "paid"):
            for who in ("Owen", "Dana", "Alex"):
                for values in ({"price": 1000}, {"receipt": photo("red")}, {"state": "draft"}, {"date": "2020-01-01"}):
                    with self.assertRaises(NO):
                        self.by(who, self.cost).write(values)
                with self.assertRaises(NO):
                    self.by(who, self.cost).unlink()
                with self.assertRaises(AccessError):
                    self.by(who, file).write({"raw": photo("red")["content"]})
                with self.assertRaises(AccessError):
                    self.by(who, file).unlink()
            if state != "paid":
                getattr(self.by("Dana", self.cost), "action_approve" if state == "asked" else "action_paid")()

    def test_no_other_photo_takes_the_place_of_the_receipt(self):
        """Neither before it is sent nor after, because the rule only allows it on the expense itself."""
        theirs = self.by("Owen", self.env["ir.attachment"]).create({"name": "other.jpg", "raw": photo("red")["content"]})
        cost = self.spend("Owen")
        for step in ("draft", "asked"):
            with self.assertRaises(NO):
                self.by("Owen", theirs).write({"res_model": "staff.cost", "res_id": cost.id, "res_field": "receipt"})
            if step == "draft":
                self.by("Owen", cost).action_send()
        self.assertEqual(self.by("Dana", cost).receipt.content, base64.b64decode(photo()["content"]))

    def test_only_photos_and_pdf(self):
        for content in (b"<html><script>alert(1)</script></html>", b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"just text"):
            with self.assertRaises(NO):
                self.by("Owen", self.cost).write({"receipt": {"filename": "receipt.jpg", "content": base64.b64encode(content).decode()}})
        self.by("Owen", self.cost).write({"receipt": {"filename": "receipt.pdf", "content": base64.b64encode(b"%PDF-1.4\ntrailer<<>>\n%%EOF").decode()}})

    def test_somebody_without_an_employee_record(self):
        self.people["Lena"].user_id = False
        with self.assertRaisesRegex(UserError, "isn't linked"):
            self.spend("Lena")

    def test_somebody_who_works_for_another_company(self):
        """They only have to choose it. A manager couldn't help them."""
        other = self.env["res.company"].create({"name": "Fern Hollow"})
        self.users["Lena"].write({"company_ids": [(4, other.id)]})
        with self.assertRaisesRegex(UserError, self.env.company.name):
            self.by("Lena", self.env["staff.cost"]).with_context(allowed_company_ids=other.ids).create({"name": "x", "price": 1})

    # ------------------------------------------------------------ several companies
    def test_the_managers_of_the_right_company_are_told(self):
        """Owen works here and has another company on the screen while he sends it."""
        other = self.env["res.company"].create({"name": "Fern Hollow"})
        mia = new_test_user(self.env, "mia-test", "hr.group_hr_user", name="Mia Test", email="mia@example.com", company_id=other.id, company_ids=[(6, 0, other.ids)])
        self.users["Owen"].write({"company_ids": [(4, other.id)]})
        self.by("Owen", self.cost).with_context(allowed_company_ids=[other.id, self.env.company.id]).action_send()
        told = self.written_to(self.cost)
        self.assertIn("Dana Test", told)
        self.assertNotIn("Mia Test", told)
        self.assertFalse(mia.partner_id & self.env["mail.message"].search([("model", "=", "staff.cost"), ("res_id", "=", self.cost.id)]).partner_ids)

    # ------------------------------------------------------------ messages, days and the start page
    def test_everybody_gets_each_message_once(self):
        self.by("Owen", self.cost).action_send()
        managers = self.written_to(self.cost)
        self.assertEqual((managers.count("Dana Test"), managers.count("Alex Test"), len(managers)), (1, 1, len(set(managers))))
        self.assertFalse({"Owen Test", "Lena Test"} & set(managers))
        with self.assertRaises(NO):  # a second click
            self.by("Owen", self.cost).action_send()
        self.by("Dana", self.cost).action_approve()
        with self.assertRaises(NO):
            self.by("Alex", self.cost).action_approve()
        self.assertEqual(self.written_to(self.cost)[len(managers):], ["Owen Test"])

    @freeze_time("2026-03-10 03:00:00")  # still March 9 in Los Angeles
    def test_the_day_is_the_one_of_the_reader_also_when_the_company_is_on_utc(self):
        self.env.company.tz = "UTC"
        self.users["Owen"].tz = "America/Los_Angeles"
        self.assertEqual(self.spend("Owen").date, date(2026, 3, 9))

    def test_the_start_page_adds_up_what_everybody_gets_back(self):
        def lines(who, order):
            return [line for part in self.by(who, self.env["staff.desk"]).load()["parts"] if part["order"] == order for line in part["lines"]]

        more = self.spend("Owen", price=7.5)
        own = self.spend("Dana", price=100)
        for cost, who in ((self.cost, "Owen"), (more, "Owen"), (own, "Dana")):
            self.by(who, cost).action_send()
        self.assertEqual({line["id"] for line in lines("Dana", 130)}, {self.cost.id, more.id})
        self.assertFalse(lines("Owen", 130) + lines("Owen", 140))
        self.by("Dana", self.cost + more).action_approve()
        self.by("Alex", own).action_approve()
        [line] = lines("Dana", 140)
        self.assertEqual((line["name"], set(line["ids"])), ("Owen Test", {self.cost.id, more.id}))
        self.assertIn("50.00", line["side"])
        self.rpc("Dana", self.env["staff.cost"].browse(line["ids"]), line["method"])
        self.assertEqual(set((self.cost + more).mapped("state")), {"paid"})
        self.assertFalse(lines("Dana", 140))
        self.assertEqual([line["name"] for line in lines("Alex", 140)], ["Dana Test"])

    def test_money_in_two_currencies_is_not_added_up(self):
        first, second = self.env.company.currency_id, self.env["res.currency"].with_context(active_test=False).search([("name", "in", ("CHF", "JPY"))], limit=1)
        second.active = True
        more = self.spend("Owen", price=10)
        more.sudo().currency_id = second
        for cost in (self.cost, more):
            self.by("Owen", cost).action_send()
            self.by("Dana", cost).action_approve()
        lines = [line for part in self.by("Dana", self.env["staff.desk"]).load()["parts"] if part["order"] == 140 for line in part["lines"]]
        self.assertEqual(sorted((line["side"], line["ids"]) for line in lines), sorted([(first.format(42.5), self.cost.ids), (second.format(10), more.ids)]))

    def test_the_total_is_what_is_still_to_pay(self):
        """Not what was declined or paid already."""
        paid, declined, open_one = self.spend("Owen", price=500), self.spend("Owen", price=300), self.spend("Owen", price=70)
        for cost in (paid, declined, open_one):
            self.by("Owen", cost).action_send()
            self.assertEqual(cost.to_pay, 0)
        self.by("Dana", declined).answer = "Not for work"
        self.by("Dana", declined).action_decline()
        self.by("Dana", paid + open_one).action_approve()
        self.assertEqual((paid + declined + open_one).mapped("to_pay"), [500, 0, 70])
        self.by("Dana", paid).action_paid()
        self.assertEqual(sum((paid + declined + open_one).mapped("to_pay")), 70)

    def test_another_company_sees_nothing(self):
        self.by("Owen", self.cost).action_send()
        other = self.env["res.company"].create({"name": "Somewhere else"})
        self.users["Dana"].write({"company_ids": [(4, other.id)]})
        with self.assertRaises(JsonRpcException):
            self.rpc("Dana", self.cost, "read", fields=["name"], context={"allowed_company_ids": other.ids})
        with self.assertRaises(NO):
            self.by("Dana", self.cost).with_context(allowed_company_ids=other.ids).action_approve()
