from datetime import timedelta

from odoo import fields
from odoo.tests import Form, tagged

from .common import BridgeCase


@tagged("post_install", "-at_install")
class TestLetters(BridgeCase):
    """Who writes to the applicants: Enterprise, once. Never Community."""

    def setUp(self):
        super().setUp()
        self.template = self.env["mail.template"].create({
            "name": "Come and see us", "model_id": self.env["ir.model"]._get_id("hr.applicant"), "subject": "Come and see us", "body_html": "<p>Hello</p>",
            "partner_to": "{{ object.partner_id.id }}", "use_default_to": False})

    def assertNobodyOutsideGotMail(self):
        to = self.sent_from_here()
        self.assertFalse(to.recipient_ids.filtered("partner_share") or any("mail.example" in (mail.email_to or "") for mail in to), to.mapped("subject"))

    def test_notes_both_ways(self):
        number, casey = self.arrive()
        self.there.add("mail.message", res_id=number, body='<p><a data-oe-model="res.partner" data-oe-id="3">@Alex</a> call them</p>',
                       email_from="Alex <alex@juniperlane.example>", **{"subtype_id.internal": True})
        self.hear(self.there.last, "applicant_message")
        note = casey.message_ids[0]
        self.assertIn("call them", note.body)
        self.assertNotIn("data-oe-id", note.body)
        self.assertEqual((note.subtype_id, note.email_from), (self.env.ref("mail.mt_note"), "Alex <alex@juniperlane.example>"))
        casey.message_post(body="Can start in March", message_type="comment", subtype_xmlid="mail.mt_note")
        self.run_queue()
        ours = self.there.all("mail.message")[-1]
        self.assertIn("Can start in March", ours["body"])
        self.assertEqual((ours["subtype_id.internal"], ours["partner_ids"], ours["email_from"]), (True, [], '"Dana Whitlock" <dana@juniperlane.example>'))
        self.hear(ours["id"], "applicant_message")
        self.assertEqual(len(casey.message_ids.filtered(lambda one: one.message_type == "comment")), 2, "Our own note doesn't come back")
        self.assertFalse(self.there.emails)
        self.assertNobodyOutsideGotMail()

    def test_an_address_that_somebody_gave_themselves(self):
        """Enterprise looks for the author by the email address, and everybody can change their own here."""
        _number, casey = self.arrive()
        for login, address in (("dana.test", {"email_from": '"Dana Whitlock" <alex@juniperlane.example>', "author_id": False}),
                               ("dana@juniperlane.example", {"email_from": '"Dana Whitlock" <dana@juniperlane.example>'})):
            self.dana.login = login
            self.dana.with_user(self.dana).email = "alex@juniperlane.example"
            casey.message_post(body=f"From {login}", message_type="comment", subtype_xmlid="mail.mt_note")
            self.run_queue()
            ours = self.there.all("mail.message")[-1]
            self.assertIn(login, ours["body"])
            self.assertEqual({name: ours.get(name) for name in ("email_from", "author_id") if name in ours}, address)

    def test_an_email_to_the_applicant(self):
        number, casey = self.arrive()
        file = self.env["ir.attachment"].with_user(self.dana).create({"name": "map.txt", "raw": b"Turn left", "res_model": "mail.compose.message", "res_id": 0})
        message = casey.message_post(body="Come on Tuesday", message_type="comment", subtype_xmlid="mail.mt_comment", partner_ids=casey.partner_id.ids,
                                     attachment_ids=file.ids)
        self.run_queue()
        self.assertEqual(self.there.emails, [("casey@mail.example", "Your application: Greenhouse Helper")])
        ours = self.there.all("mail.message")[-1]
        self.assertEqual((ours["message_id"], ours["partner_ids"]), (message.message_id, [self.there.row(number)["partner_id"]]))
        self.assertEqual([self.there.row(one, "ir.attachment")["name"] for one in ours["attachment_ids"]], ["map.txt"])
        self.jobs._add_work("out", "applicant_message", message.id)  # once more, after a try that broke off
        self.run_queue()
        self.assertEqual((len(self.there.emails), len(self.there.all("ir.attachment"))), (1, 2))
        self.assertNobodyOutsideGotMail()

    def test_colleagues_still_hear_from_us(self):
        _number, casey = self.arrive()
        lena = self.env["res.users"].create({"name": "Lena Marsh", "login": "lena.letters", "email": "lena@juniperlane.example"})
        casey.message_post(body="What do you think?", message_type="comment", subtype_xmlid="mail.mt_note",
                           partner_ids=(lena.partner_id | casey.partner_id).ids)
        self.assertEqual(casey.message_ids[0].notified_partner_ids, lena.partner_id)
        self.assertNobodyOutsideGotMail()

    def test_stage_with_an_email(self):
        stage = self.env["hr.recruitment.stage"].create({"name": "Trial day", "template_id": self.template.id})
        number, casey = self.arrive()
        casey.stage_id = stage
        self.run_queue()
        self.assertEqual(self.there.row(self.there.row(number)["stage_id"], "hr.recruitment.stage")["name"], "Trial day")
        self.applicants.create({"partner_name": "Rosa Delgado", "email_from": "rosa@mail.example", "stage_id": stage.id})
        self.assertNobodyOutsideGotMail()
        # For somebody who is only here, everything is as before.
        self.env["ir.config_parameter"].set_str("staff_bridge.key", "")
        self.applicants.create({"partner_name": "Sol Reyes", "email_from": "sol@mail.example", "stage_id": stage.id})
        self.assertEqual(self.sent_from_here().subject, "Come and see us")

    def refuse(self, applicants, **values):
        model = "applicant.refuse.single" if len(applicants) == 1 else "applicant.get.refuse.reason"
        reason = self.env["hr.applicant.refuse.reason"].create({"name": "Does not fit", "template_id": self.template.id})
        with Form(self.env[model].with_user(self.dana).with_context(default_applicant_ids=applicants.ids)) as dialog:
            dialog.refuse_reason_id = reason
            for name, value in values.items():
                dialog[name] = value
        dialog.record.action_refuse_reason_apply()
        self.run_queue()

    def test_refused_with_an_email(self):
        number, casey = self.arrive()
        self.refuse(casey)
        there = self.there.row(number)
        self.assertEqual((casey.active, there["active"], there["refuse_reason_id"]), (False, False, 1))
        self.hear(number)
        self.jobs._add_work("out", "applicant", casey.id)
        self.run_queue()
        self.assertEqual(self.there.emails, [("casey@mail.example", "refused")], "Once")
        self.assertNobodyOutsideGotMail()
        casey.action_unarchive()
        self.run_queue()
        self.assertEqual((there["active"], there["refuse_reason_id"], casey.refuse_reason_id.id), (True, False, False))

    def test_refused_without_an_email(self):
        number, casey = self.arrive()
        self.refuse(casey, send_mail=False)
        self.assertFalse(self.there.row(number)["active"] or self.there.emails)

    def test_refused_there(self):
        number, casey = self.arrive()
        self.there.row(number).update(active=False, refuse_reason_id=1, refuse_date="2026-11-05 08:00:00")
        self.hear(number)
        self.assertEqual((casey.active, casey.refuse_reason_id.name, str(casey.refuse_date), casey.application_status),
                         (False, "Does not fit", "2026-11-05 08:00:00", "refused"))
        self.assertFalse(self.there.emails or self.jobs.search([("direction", "=", "out")]))
        self.assertNobodyOutsideGotMail()

    def test_refuse_some_from_here_and_some_from_there(self):
        _number, casey = self.arrive()
        self.env["ir.config_parameter"].set_str("staff_bridge.key", "")
        sol = self.applicants.create({"partner_name": "Sol Reyes", "email_from": "sol@mail.example"})
        self.refuse(casey | sol)
        self.assertEqual(self.there.emails, [("casey@mail.example", "refused")])
        self.assertEqual(self.sent_from_here().recipient_ids, sol.partner_id)

    def test_email_to_many(self):
        _number, casey = self.arrive()
        self.env["mail.compose.message"].with_user(self.dana).create({
            "composition_mode": "mass_mail", "model": "hr.applicant", "res_ids": casey.ids, "template_id": self.template.id,
            "subject": "We are closed on Monday", "body": "<p>See you on Tuesday</p>", "partner_ids": casey.partner_id.ids})._action_send_mail()
        self.run_queue()
        self.assertEqual(self.there.emails, [("casey@mail.example", "We are closed on Monday")])
        self.assertNobodyOutsideGotMail()

    def test_interview_in_the_calendar(self):
        _number, casey = self.arrive()
        owen = self.env["res.users"].create({"name": "Owen Pryce", "login": "owen.letters", "email": "owen@juniperlane.example", "notification_type": "email"})
        self.before = self.mails.search([]).ids
        start = fields.Datetime.now().replace(microsecond=0) + timedelta(days=3)
        meeting = self.env["calendar.event"].with_user(self.dana).create({
            "name": "Interview with Casey", "applicant_id": casey.id, "start": start, "stop": start + timedelta(hours=1),
            "partner_ids": [(6, 0, (casey.partner_id | self.dana.partner_id | owen.partner_id).ids)]})
        self.run_queue()
        self.assertEqual([to for to, _subject in self.there.emails], ["casey@mail.example"])
        self.assertIn("Interview with Casey", self.there.emails[0][1])
        self.assertEqual(self.sent_from_here().recipient_ids, owen.partner_id, "Colleagues are invited from here, as always")
        meeting.write({"start": start + timedelta(days=1), "stop": start + timedelta(days=1, hours=1)})
        self.run_queue()
        self.assertEqual(len(self.there.emails), 2, "They hear about the new time as well")
        self.assertNobodyOutsideGotMail()
        self.env["calendar.event.archive.or.unlink.wizard"].with_user(self.dana).create({"calendar_event_id": meeting.id}).action_send_mail_and_unlink()
        self.run_queue()
        self.assertEqual((len(self.there.emails), meeting.exists()), (3, meeting.browse()), "And when it is called off")
        self.assertNobodyOutsideGotMail()
        self.assertIn(owen.partner_id, self.sent_from_here().filtered(lambda mail: "Canceled" in mail.subject).recipient_ids, "Colleagues hear it from here")

    def test_several_interviews_called_off(self):
        calendar, start = self.env["calendar.event"].with_user(self.dana), fields.Datetime.now().replace(microsecond=0) + timedelta(days=3)
        people = [self.arrive(name=name)[1] for name in ("Casey Moreno", "Noor Haddad")]
        meetings = calendar.create([{
            "name": f"Interview with {one.partner_name}", "applicant_id": one.id, "start": start, "stop": start + timedelta(hours=1),
            "partner_ids": [(6, 0, (one.partner_id | self.dana.partner_id).ids)]} for one in people])
        self.run_queue()
        self.there.emails.clear()
        dialog = self.env["calendar.event.multi.archive.or.unlink.wizard"].with_user(self.dana).create({"calendar_event_ids": meetings.ids})
        dialog.action_send_mails_and_unlink()
        self.run_queue()
        self.assertEqual(sorted(to for to, _subject in self.there.emails), ["casey@mail.example", "noor@mail.example"])
        self.assertNobodyOutsideGotMail()

    def test_the_resume_stays_out_of_the_calendar(self):
        """Odoo copies it into the meeting, where every colleague can open it."""
        _number, casey = self.arrive()
        start = fields.Datetime.now().replace(microsecond=0) + timedelta(days=3)
        meeting = self.env["calendar.event"].with_user(self.dana).with_context(default_applicant_id=casey.id).create({
            "name": "Interview", "start": start, "stop": start + timedelta(hours=1), "partner_ids": [(6, 0, self.dana.partner_id.ids)]})
        self.assertEqual(meeting.applicant_id, casey)
        self.assertFalse(self.env["ir.attachment"].search([("res_model", "=", "calendar.event"), ("res_id", "=", meeting.id)]))
        self.assertEqual(casey.attachment_ids.name, "resume.pdf")
