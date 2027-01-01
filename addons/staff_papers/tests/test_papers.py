import base64
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import JsonRpcException, tagged
from odoo.tools import format_time, mute_logger

from odoo.addons.staff_own.tests.common import NO, StaffCase


def pdf(text):
    return {"filename": "rules.pdf", "content": base64.b64encode(b"%PDF-1.4\n% " + text.encode() + b"\ntrailer<<>>\n%%EOF").decode()}


@tagged("post_install", "-at_install")
class TestPapers(StaffCase):

    def setUp(self):
        super().setUp()
        self.everybody = self.env["hr.employee"].search([("company_id", "=", self.env.company.id)])
        self.paper = self.by("Dana", self.env["staff.paper"]).create({"name": "Safety", "body": "<p>Roll up the hoses.</p>", "file": pdf("one")})

    def sign_of(self, who, paper=None):
        return self.env["staff.paper.sign"].search([("paper_id", "=", (paper or self.paper).id), ("employee_id", "=", self.people[who].id)])

    def sign(self, who, name=None, paper=None):
        sign = self.by(who, self.sign_of(who, paper))
        sign.signed_name = name or f"{who} Test"
        sign.with_context(read_fingerprint=sign.paper_fingerprint).action_sign()
        return sign

    # ------------------------------------------------------------ signing
    def test_sign_with_the_full_name(self):
        self.by("Dana", self.paper).action_ask()
        for wrong in ("", "Owen", "Lena Test", "x"):
            with self.assertRaises(NO):
                self.sign("Owen", wrong or " ")
        sign = self.sign("Owen", " owen   TEST ")
        self.assertEqual((sign.state, sign.signed_name, sign.signed_by_id, sign.fingerprint), ("signed", "owen TEST", self.users["Owen"], self.paper.fingerprint))
        self.assertTrue(sign.signed_on)
        self.assertEqual((self.paper.signed, self.paper.asked), (1, len(self.everybody)))

    def test_accents_do_not_matter(self):
        self.people["Owen"].name = "Zoë Núñez"
        self.by("Dana", self.paper).action_ask()
        self.assertEqual(self.sign("Owen", "Zoe Nunez").state, "signed")

    def test_nobody_signs_for_somebody_else(self):
        self.by("Dana", self.paper).action_ask()
        sign = self.sign_of("Owen")
        for who in ("Lena", "Dana", "Alex"):
            with self.assertRaises(NO):
                self.by(who, sign).write({"signed_name": "Owen Test"})
            with self.assertRaises(NO):
                self.by(who, sign).with_context(read_fingerprint=self.paper.fingerprint).action_sign()
        for who in ("Owen", "Dana", "Alex"):
            for values in ({"state": "signed"}, {"signed_on": "2020-01-01 10:00:00"}, {"fingerprint": "x"}, {"employee_id": self.people["Lena"].id}):
                with self.assertRaises(NO):
                    self.by(who, sign).write(values)
            with self.assertRaises(NO):
                self.by(who, self.env["staff.paper.sign"]).create({"paper_id": self.paper.id, "employee_id": self.people["Lena"].id, "state": "signed", "signed_name": "Lena Test"})
            with self.assertRaises(NO):
                self.by(who, sign).unlink()

    def test_only_what_was_on_the_screen_is_signed(self):
        self.by("Dana", self.paper).action_ask()
        sign = self.by("Owen", self.sign_of("Owen"))
        seen = sign.paper_fingerprint
        self.by("Dana", self.paper).write({"body": "<p>Roll up the hoses. Lock the door.</p>"})
        sign = self.by("Owen", sign)
        sign.signed_name = "Owen Test"
        for fingerprint in (seen, None):
            with self.assertRaises(NO):
                sign.with_context(read_fingerprint=fingerprint).action_sign()
        self.assertEqual(self.sign("Owen").state, "signed")

    # ------------------------------------------------------------ what is signed stays
    def test_a_signed_paper_stays_as_it_is(self):
        self.by("Dana", self.paper).action_ask()
        self.sign("Owen")
        file = self.env["ir.attachment"].search([("res_model", "=", "staff.paper"), ("res_field", "=", "file"), ("res_id", "=", self.paper.id)])
        self.assertEqual(len(file), 1)
        for who in ("Dana", "Alex", "Owen"):
            for values in ({"body": "<p>x</p>"}, {"name": "x"}, {"file": pdf("two")}, {"file": False}, {"version": 5}):
                with self.assertRaises(NO):
                    self.by(who, self.paper).write(values)
            with self.assertRaises(NO):
                self.by(who, self.paper).unlink()
            for values in ({"raw": pdf("two")["content"]}, {"res_id": 0}, {"res_field": False}, {"name": "other.pdf"}):
                with self.assertRaises(NO):
                    self.by(who, file).write(values)
            with self.assertRaises(NO):
                self.by(who, file).unlink()
            with self.assertRaises(NO):
                self.by(who, self.env["ir.attachment"]).create({"name": "x.pdf", "res_model": "staff.paper", "res_field": "file", "res_id": self.paper.id, "raw": pdf("two")["content"]})
        for values in ({"body": "<p>x</p>"}, {"file": pdf("two")}):  # code that runs with all rights neither
            with self.assertRaises(NO):
                self.paper.sudo().write(values)
        with self.assertRaises(NO):
            self.sign_of("Owen").sudo().write({"signed_name": "Somebody"})
        with self.assertRaises(NO):
            self.sign_of("Owen").sudo().unlink()
        self.by("Owen", self.env["ir.attachment"]).create({"name": "notes.txt", "raw": "aGk="})  # everything else works as before

    def test_a_change_past_the_screen_is_noticed(self):
        self.by("Dana", self.paper).action_ask()
        self.sign("Owen")
        self.assertFalse(self.by("Dana", self.paper).changed)
        self.env.cr.execute("UPDATE staff_paper SET body = '<p>Something else</p>' WHERE id = %s", [self.paper.id])
        self.assertTrue(self.by("Dana", self.paper).changed)

    def test_a_new_version_has_to_be_signed_again(self):
        self.by("Dana", self.paper).action_ask()
        self.sign("Owen")
        new = self.env["staff.paper"].browse(self.by("Dana", self.paper).action_new_version()["res_id"])
        self.assertEqual((new.version, new.previous_id, new.body, new.file.content), (2, self.paper, self.paper.body, self.paper.file.content))
        self.assertEqual((new.asked, self.paper.active, self.paper.signed, self.paper.asked), (0, False, 1, 1))
        self.assertFalse(self.sign_of("Lena"))  # nobody has to sign the old one any more
        self.by("Dana", new).write({"body": "<p>Lock the door.</p>"})
        self.by("Dana", new).action_ask()
        self.assertEqual(self.sign("Owen", paper=new).state, "signed")
        self.assertNotEqual(self.sign_of("Owen").fingerprint, self.sign_of("Owen", new).fingerprint)

    # ------------------------------------------------------------ who sees what
    def test_staff_see_only_what_they_were_asked_to_sign(self):
        self.by("Dana", self.paper).write({"who": "some", "employee_ids": [(6, 0, self.people["Owen"].ids)]})
        self.by("Dana", self.paper).action_ask()
        sign = self.sign_of("Owen")
        self.assertEqual(self.by("Owen", sign).body, "<p>Roll up the hoses.</p>")
        self.assertHidden("Lena", sign, "state")
        for who in ("Owen", "Lena"):
            with self.assertRaises(NO):
                self.by(who, self.paper).read(["name"])
            with self.assertRaises(NO):
                self.by(who, self.env["staff.paper"]).search([])
            with self.assertRaises(JsonRpcException):
                self.rpc(who, self.paper, "web_read", specification={"body": {}})
            with self.assertRaises(NO):
                self.by(who, self.env["staff.paper"]).create({"name": "x"})
            for button in ("action_ask", "action_remind", "action_new_version"):
                with self.assertRaises(NO):
                    getattr(self.by(who, self.paper), button)()
            self.assertEqual(self.file(who, f"/web/content/staff.paper/{self.paper.id}/file").status_code, 404)
        own = self.file("Owen", f"/web/content/staff.paper.sign/{sign.id}/file")
        self.assertEqual((own.status_code, own.content), (200, self.paper.file.content))
        self.assertEqual(self.file("Lena", f"/web/content/staff.paper.sign/{sign.id}/file").status_code, 404)

    def test_typing_does_not_open_other_papers(self):
        """The form may send any number of a paper along. The answer is still only about the one they were asked to sign."""
        self.by("Dana", self.paper).action_ask()
        warning = self.by("Dana", self.env["staff.paper"]).create({"name": "SECRET title", "body": "<p>SECRET text</p>", "file": pdf("SECRET file")})
        warning.write({"who": "some", "employee_ids": [(6, 0, self.people["Lena"].ids)]})
        warning.action_ask()
        sign, shown = self.sign_of("Owen"), ("name", "body", "file", "version", "paper_fingerprint", "display_name")
        for values in ({"paper_id": warning.id}, {"paper_id": {"id": warning.id}}, {"paper_id": warning.id, "signed_name": "x"}, {"employee_id": self.people["Lena"].id}):
            answer = self.typed("Owen", sign, values, *shown)
            self.assertNotIn("SECRET", answer)
            self.assertNotIn(warning.fingerprint, answer)
        self.assertIn("Owen Test", self.typed("Owen", sign, {"signed_name": "Owen Test"}, "signed_name"))  # what they may type still arrives

    def test_no_other_file_takes_the_place_of_a_signed_one(self):
        theirs = self.by("Dana", self.env["ir.attachment"]).create({"name": "old.pdf", "raw": pdf("SWAPPED")["content"]})  # older than the one of the paper
        paper = self.by("Dana", self.env["staff.paper"]).create({"name": "Alarm", "file": pdf("the real one")})
        paper.action_ask()
        self.sign("Owen", paper=paper)
        near = self.by("Dana", self.env["ir.attachment"]).create({"name": "near.pdf", "raw": pdf("SWAPPED")["content"], "res_model": "staff.paper", "res_id": paper.id})
        for who in ("Dana", "Alex", "Owen"):
            for file, values in ((theirs, {"res_model": "staff.paper", "res_id": paper.id, "res_field": "file"}), (near, {"res_field": "file"})):
                with self.assertRaises(NO):
                    self.by(who, file).write(values)
        with self.assertRaises(JsonRpcException):
            self.rpc("Dana", theirs, "write", {"res_model": "staff.paper", "res_id": paper.id, "res_field": "file"})
        self.assertIn(b"the real one", self.file("Owen", f"/web/content/staff.paper.sign/{self.sign_of('Owen', paper).id}/file").content)
        self.by("Dana", theirs).write({"res_model": "staff.paper", "res_id": paper.id})  # next to it, not in its place

    def test_who_signed_sees_that_it_was_changed(self):
        self.by("Dana", self.paper).action_ask()
        self.sign("Owen")
        self.assertFalse(self.by("Owen", self.sign_of("Owen")).changed)
        self.env.cr.execute("UPDATE staff_paper SET body = '<p>Something else</p>' WHERE id = %s", [self.paper.id])
        self.assertTrue(self.by("Owen", self.sign_of("Owen")).changed)
        self.assertFalse(self.by("Lena", self.sign_of("Lena")).changed)  # nothing signed yet

    def test_pictures_are_a_part_of_the_text_or_not_there(self):
        """One from another address could be another one tomorrow, with the same fingerprint."""
        elsewhere = ("<p><img src='https://example.com/a.png'></p>", "<p><img src='/web/image/1'></p>", "<p style='background-image: url(https://example.com/a.png)'>x</p>")
        inside = "<p>Look <img src='data:image/png;base64,iVBORw0KGgo='></p>"
        for body in elsewhere:
            paper = self.by("Dana", self.env["staff.paper"]).create({"name": "Map", "body": body})  # a draft keeps it, nothing is lost
            if "http" in str(paper.body) or "/web" in str(paper.body):
                with self.assertRaises(NO):
                    paper.action_ask()
            paper.body = inside
            paper.action_ask()
            with self.assertRaises(NO):  # nor after they were asked
                paper.body = elsewhere[0]

    def test_messages_are_for_their_reader_only(self):
        self.by("Dana", self.paper).action_ask()
        message = self.env["mail.message"].search([("model", "=", "staff.paper.sign"), ("res_id", "=", self.sign_of("Owen").id)])
        self.assertEqual(message.partner_ids, self.users["Owen"].partner_id)
        with self.assertRaises(AccessError):
            self.by("Lena", message).read(["body"])

    # ------------------------------------------------------------ who is asked, and who is missing
    def test_everybody_is_asked_once_also_who_comes_later(self):
        self.by("Dana", self.paper).action_ask()
        with self.assertRaises(NO):  # everybody was asked
            self.by("Dana", self.paper).action_ask()
        self.assertEqual(sorted(self.written_to(self.paper.sign_ids)), sorted(self.everybody.user_id.filtered(lambda user: user != self.users["Dana"]).mapped("name")))
        new = self.env["hr.employee"].create({"name": "Priya Test"})
        self.assertEqual(self.by("Dana", self.paper).not_asked, 1)
        self.by("Dana", self.paper).action_ask()
        self.assertEqual((self.by("Dana", self.paper).not_asked, self.paper.asked), (0, len(self.everybody) + 1))
        new.active = False  # somebody who left is not missing
        self.assertEqual(self.by("Dana", self.paper).asked, len(self.everybody))

    def test_remind_only_who_is_missing_and_once_a_day(self):
        self.by("Dana", self.paper).write({"who": "some", "employee_ids": [(6, 0, [self.people[who].id for who in ("Owen", "Lena", "Theo", "Dana")])]})
        self.by("Dana", self.paper).action_ask()
        self.sign("Owen")
        before = self.written_to(self.paper.sign_ids)
        self.by("Dana", self.paper).action_remind()  # they were asked today
        self.assertEqual(self.written_to(self.paper.sign_ids), before)
        self.sign_of("Lena").sudo().reminded_on = fields.Date.today() - timedelta(days=2)
        self.by("Dana", self.paper).action_remind()
        self.by("Alex", self.paper).action_remind()
        self.assertEqual(self.written_to(self.paper.sign_ids)[len(before):], ["Lena Test"])

    def test_a_paper_that_is_put_away_waits_for_nobody(self):
        self.by("Dana", self.paper).action_ask()
        self.sign("Owen")
        self.by("Dana", self.paper).action_archive()
        self.assertFalse(self.sign_of("Lena"))
        self.assertTrue(self.sign_of("Owen"))

    def test_the_start_page_says_what_waits(self):
        def lines(who, order):
            return [line for part in self.by(who, self.env["staff.desk"]).load()["parts"] if part["order"] == order for line in part["lines"]]

        self.assertFalse(lines("Owen", 10))
        self.by("Dana", self.paper).action_ask()
        self.assertEqual([line["id"] for line in lines("Owen", 10)], self.sign_of("Owen").ids)
        self.sign("Owen")
        self.assertFalse(lines("Owen", 10) + lines("Owen", 120))
        self.assertEqual([line["side"] for line in lines("Dana", 120)], [f"1 of {len(self.everybody)}"])

    def test_another_company_sees_nothing(self):
        self.by("Dana", self.paper).action_ask()
        other = self.env["res.company"].create({"name": "Somewhere else"})
        self.users["Dana"].write({"company_ids": [(4, other.id)]})
        for records in (self.paper, self.sign_of("Owen")):
            self.assertFalse(self.by("Dana", records).with_context(allowed_company_ids=other.ids).search([]))
            with self.assertRaises(NO):
                self.by("Dana", records).with_context(allowed_company_ids=other.ids).read(["name"])
        for button in ("action_ask", "action_remind", "action_new_version"):
            with self.assertRaises(NO):
                getattr(self.by("Dana", self.paper).with_context(allowed_company_ids=other.ids), button)()

    def test_only_pdf_files_and_nothing_empty(self):
        with self.assertRaises(NO):
            self.by("Dana", self.paper).write({"file": {"filename": "rules.pdf", "content": base64.b64encode(b"<html>hello</html>").decode()}})
        with self.assertRaises(NO):
            self.by("Dana", self.env["staff.paper"]).create({"name": "Empty", "body": "<p><br></p>"}).action_ask()

    # ------------------------------------------------------------ on paper
    def test_printed_with_the_signatures(self):
        self.by("Dana", self.paper).action_ask()
        self.sign("Owen", "owen test")
        page = self.file("Dana", self.by("Dana", self.paper).action_print()["url"])
        self.assertEqual(page.status_code, 200)
        for words in ("Roll up the hoses.", "owen test", "owen-test", self.paper.fingerprint, "Not signed yet: ", "Lena Test", "America/Chicago", "rules.pdf"):
            self.assertIn(words, page.text)
        self.assertIn(format_time(self.env(user=self.users["Dana"]), self.sign_of("Owen").signed_on, tz="America/Chicago", time_format="short"), page.text)
        self.assertNotIn("not the text that was signed", page.text)
        new = self.env["staff.paper"].browse(self.by("Dana", self.paper).action_new_version()["res_id"])
        self.assertIn("owen test", self.file("Dana", f"/staff_papers/print/{self.paper.id}").text, "An old version can be printed too")
        self.assertIn("Nobody has signed yet.", self.file("Dana", f"/staff_papers/print/{new.id}").text)
        self.env.cr.execute("UPDATE staff_paper SET body = '<p>Leave the hoses.</p>' WHERE id = %s", [self.paper.id])
        self.env.invalidate_all()
        self.assertIn("not the text that was signed", self.file("Dana", f"/staff_papers/print/{self.paper.id}").text)

    def test_everybody_prints_only_their_own_copy(self):
        self.by("Dana", self.paper).action_ask()
        self.sign("Lena")
        mine = self.sign("Owen")
        page = self.file("Owen", mine.action_print()["url"])
        self.assertIn("Owen Test", page.text)
        self.assertIn("Roll up the hoses.", page.text)
        self.assertNotIn("Lena", page.text)
        self.assertEqual(self.file("Owen", f"/web/content/staff.paper.sign/{mine.id}/file").content, self.paper.file.content)
        for url in (f"/staff_papers/print/{self.paper.id}", f"/staff_papers/copy/{self.sign_of('Lena').id}", "/staff_papers/copy/999999", "/staff_papers/print/999999"):
            with mute_logger("odoo.http"):
                self.assertEqual(self.file("Owen", url).status_code, 404, url)
